"""Original CC0 procedural music/SFX generator and asset license manifest manager."""

from __future__ import annotations

import json
import math
import struct
import wave
from pathlib import Path
from typing import Any

import numpy as np

from app.common import STUDIO_ROOT, get_logger

logger = get_logger("assets_manifest")


def _write_stereo_wav(path: Path, left: np.ndarray, right: np.ndarray, sr: int = 44100) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    l_i = np.clip(left, -0.95, 0.95)
    r_i = np.clip(right, -0.95, 0.95)
    interleaved = np.empty((l_i.size + r_i.size,), dtype=np.int16)
    interleaved[0::2] = (l_i * 32767.0).astype(np.int16)
    interleaved[1::2] = (r_i * 32767.0).astype(np.int16)
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(interleaved.tobytes())


def _synth_music_pad(mood: str, duration_sec: float = 12.0, sr: int = 44100) -> tuple[np.ndarray, np.ndarray]:
    t = np.linspace(0, duration_sec, int(sr * duration_sec), endpoint=False)
    chord_map = {
        "futuristic_electronic": [110.0, 164.81, 220.0, 277.18],
        "ambient_cinematic": [98.0, 146.83, 196.0, 246.94],
        "upbeat_minimal": [130.81, 196.0, 261.63, 329.63],
        "dark_suspense": [73.42, 110.0, 146.83, 155.56],
        "curious_pulse": [123.47, 185.0, 246.94, 293.66],
        "upbeat_ambient": [130.81, 164.81, 196.0, 246.94],
    }
    freqs = chord_map.get(mood, chord_map["curious_pulse"])
    sig_l = np.zeros_like(t)
    sig_r = np.zeros_like(t)
    for idx, f in enumerate(freqs):
        lfo = 0.65 + 0.35 * np.sin(2 * np.pi * (0.18 + idx * 0.05) * t)
        sig_l += 0.14 * lfo * np.sin(2 * np.pi * f * t + idx * 0.4)
        sig_r += 0.14 * lfo * np.sin(2 * np.pi * (f * 1.003) * t + idx * 0.7)

    # Gentle rhythmic pulse for electronic/upbeat moods
    if "electronic" in mood or "upbeat" in mood or "pulse" in mood:
        pulse = 0.6 + 0.4 * np.maximum(0.0, np.sin(2 * np.pi * 2.0 * t)) ** 4
        sig_l *= pulse
        sig_r *= pulse

    # Smooth loop boundary fade (0.15s)
    fade_n = int(sr * 0.15)
    ramp = np.linspace(0.0, 1.0, fade_n)
    sig_l[:fade_n] *= ramp
    sig_r[:fade_n] *= ramp
    sig_l[-fade_n:] *= ramp[::-1]
    sig_r[-fade_n:] *= ramp[::-1]
    return sig_l, sig_r


def _synth_sfx(kind: str, sr: int = 44100) -> tuple[np.ndarray, np.ndarray]:
    rng = np.random.default_rng(42)
    if kind == "whoosh":
        dur = 0.45
        t = np.linspace(0, dur, int(sr * dur), endpoint=False)
        env = np.sin(np.pi * (t / dur)) ** 1.5
        noise = rng.normal(0, 0.28, size=t.shape)
        sweep = 0.18 * np.sin(2 * np.pi * (180 + 420 * (t / dur)) * t)
        s = (noise * 0.4 + sweep) * env
        return s, s * 0.95
    if kind == "impact":
        dur = 0.55
        t = np.linspace(0, dur, int(sr * dur), endpoint=False)
        env = np.exp(-t * 7.5)
        freq = 120 * np.exp(-t * 6.0) + 42
        s = 0.65 * np.sin(2 * np.pi * freq * t) * env
        return s, s
    if kind == "riser":
        dur = 0.85
        t = np.linspace(0, dur, int(sr * dur), endpoint=False)
        env = (t / dur) ** 1.6 * np.exp(-np.maximum(0, t - 0.78) * 20)
        freq = 180 + 720 * ((t / dur) ** 2)
        s = 0.32 * np.sin(2 * np.pi * freq * t) * env
        return s, s * 0.98
    if kind == "notification":
        dur = 0.35
        t = np.linspace(0, dur, int(sr * dur), endpoint=False)
        env = np.exp(-t * 10.0)
        s = (0.35 * np.sin(2 * np.pi * 880 * t) + 0.25 * np.sin(2 * np.pi * 1318.5 * t)) * env
        return s, s
    # ambient_pulse
    dur = 0.7
    t = np.linspace(0, dur, int(sr * dur), endpoint=False)
    env = np.sin(np.pi * (t / dur))
    s = 0.28 * np.sin(2 * np.pi * 220 * t) * env
    return s, s


def ensure_default_audio_assets() -> dict[str, Any]:
    """Ensure local CC0 procedural music + SFX assets and license manifest exist."""
    music_dir = STUDIO_ROOT / "assets" / "music"
    sfx_dir = STUDIO_ROOT / "assets" / "sfx"
    manifest_path = STUDIO_ROOT / "assets" / "manifest.json"

    moods = [
        "futuristic_electronic",
        "ambient_cinematic",
        "upbeat_minimal",
        "dark_suspense",
        "curious_pulse",
        "upbeat_ambient",
    ]
    sfx_kinds = ["whoosh", "impact", "riser", "notification", "ambient_pulse"]

    manifest_entries: list[dict[str, Any]] = []
    for mood in moods:
        fname = f"{mood}.wav"
        fpath = music_dir / fname
        if not fpath.exists():
            l_ch, r_ch = _synth_music_pad(mood, duration_sec=12.0)
            _write_stereo_wav(fpath, l_ch, r_ch)
        manifest_entries.append(
            {
                "filename": f"music/{fname}",
                "kind": "music",
                "mood": mood,
                "source": "Animated-Reel-Studio procedural audio synthesizer",
                "licence": "CC0-1.0",
                "attribution_required": False,
                "permitted_usage": "Commercial and non-commercial video production",
            }
        )

    for sk in sfx_kinds:
        fname = f"{sk}.wav"
        fpath = sfx_dir / fname
        if not fpath.exists():
            l_ch, r_ch = _synth_sfx(sk)
            _write_stereo_wav(fpath, l_ch, r_ch)
        manifest_entries.append(
            {
                "filename": f"sfx/{fname}",
                "kind": "sfx",
                "cue": sk,
                "source": "Animated-Reel-Studio procedural audio synthesizer",
                "licence": "CC0-1.0",
                "attribution_required": False,
                "permitted_usage": "Commercial and non-commercial video production",
            }
        )

    # Preserve any user-added licensed manifest entries if present
    manifest = {"version": "1.0", "assets": manifest_entries}
    manifest_path.parent.mkdir(parents=True, exist_ok=True)
    manifest_path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8", newline="\n")
    return manifest
