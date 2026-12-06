"""FFmpeg audio mixing: voice narration + looped music ducking + timed SFX + LUFS normalization."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from app.audio.assets_manifest import ensure_default_audio_assets
from app.common import STUDIO_ROOT, get_ffmpeg_bin, get_logger, load_settings, run_cmd

logger = get_logger("mixer")


def mix_reel_audio(
    storyboard: dict[str, Any],
    voice_wav: Path | None,
    out_wav: Path,
    custom_music_path: Path | None = None,
) -> dict[str, Any]:
    """Mix narration, mood-matched music with sidechain ducking, and scene-timed SFX."""
    ensure_default_audio_assets()
    settings = load_settings()
    audio_cfg = settings.get("audio", {})
    ffmpeg = get_ffmpeg_bin()

    total_dur = max(2.0, float(storyboard.get("estimated_duration_sec", 15.0)))
    mood = str(storyboard.get("music_mood", "curious_pulse"))
    music_vol = float(audio_cfg.get("music_volume", 0.18))
    sfx_vol = float(audio_cfg.get("sfx_volume", 0.35))
    fade_in = float(audio_cfg.get("fade_in_sec", 0.8))
    fade_out = float(audio_cfg.get("fade_out_sec", 1.5))
    lufs = float(audio_cfg.get("target_lufs", -14.0))
    tp = float(audio_cfg.get("true_peak_db", -1.5))
    lim = float(audio_cfg.get("limiter_limit", 0.94))

    missing_assets: list[str] = []
    music_path = custom_music_path if (custom_music_path and custom_music_path.exists()) else (STUDIO_ROOT / "assets" / "music" / f"{mood}.wav")
    if not music_path.exists():
        missing_assets.append(f"music/{mood}.wav")
        fallback_music = sorted((STUDIO_ROOT / "assets" / "music").glob("*.wav"))
        music_path = fallback_music[0] if fallback_music else None

    # Collect timed SFX cues from storyboard scenes
    sfx_events: list[tuple[Path, int]] = []
    for sc in storyboard.get("scenes", []):
        cue = str(sc.get("sfx_cue", "none"))
        if cue and cue != "none":
            sfx_file = STUDIO_ROOT / "assets" / "sfx" / f"{cue}.wav"
            if sfx_file.exists():
                delay_ms = max(0, int(round(float(sc["start_sec"]) * 1000)))
                sfx_events.append((sfx_file, delay_ms))
            else:
                missing_assets.append(f"sfx/{cue}.wav")

    # Limit simultaneous filtergraph inputs for clean low-RAM mixing (cap at 12 SFX events)
    sfx_events = sfx_events[:12]

    input_args: list[str] = []
    fg_parts: list[str] = []
    has_voice = bool(voice_wav and voice_wav.exists())

    if has_voice:
        input_args.extend(["-i", str(voice_wav)])
        fg_parts.append(
            f"[0:a]aresample=48000,aformat=channel_layouts=stereo,highpass=f=80,apad=whole_dur={total_dur:.3f},asplit=2[v_main][v_sc]"
        )
    else:
        input_args.extend(["-f", "lavfi", "-t", f"{total_dur:.3f}", "-i", "anullsrc=channel_layout=stereo:sample_rate=48000"])
        fg_parts.append("[0:a]aresample=48000[v_main]")

    mix_labels = ["[v_main]"]
    next_idx = 1

    if music_path and music_path.exists():
        input_args.extend(["-stream_loop", "-1", "-t", f"{total_dur:.3f}", "-i", str(music_path)])
        fade_out_st = max(0.0, total_dur - fade_out)
        fg_parts.append(
            f"[{next_idx}:a]aresample=48000,aformat=channel_layouts=stereo,"
            f"volume={music_vol:.2f},afade=t=in:st=0:d={fade_in:.2f},afade=t=out:st={fade_out_st:.2f}:d={fade_out:.2f}[mus_raw]"
        )
        if has_voice and audio_cfg.get("duck_music", True):
            fg_parts.append("[mus_raw][v_sc]sidechaincompress=threshold=0.03:ratio=6:attack=20:release=260[mus_duck]")
            mix_labels.append("[mus_duck]")
        else:
            mix_labels.append("[mus_raw]")
        next_idx += 1

    for s_idx, (s_path, delay_ms) in enumerate(sfx_events):
        input_args.extend(["-i", str(s_path)])
        fg_parts.append(
            f"[{next_idx}:a]aresample=48000,aformat=channel_layouts=stereo,volume={sfx_vol:.2f},adelay={delay_ms}|{delay_ms}[sfx{s_idx}]"
        )
        mix_labels.append(f"[sfx{s_idx}]")
        next_idx += 1

    if len(mix_labels) > 1:
        fg_parts.append(
            f"{''.join(mix_labels)}amix=inputs={len(mix_labels)}:duration=first:normalize=0,"
            f"loudnorm=I={lufs}:TP={tp}:LRA=11,alimiter=limit={lim}[a_out]"
        )
    else:
        fg_parts.append(f"{mix_labels[0]}loudnorm=I={lufs}:TP={tp}:LRA=11,alimiter=limit={lim}[a_out]")

    out_wav.parent.mkdir(parents=True, exist_ok=True)
    cmd = [
        ffmpeg, "-y", "-hide_banner", "-loglevel", "error",
        "-threads", "2",
        *input_args,
        "-filter_complex", ";".join(fg_parts),
        "-map", "[a_out]",
        "-t", f"{total_dur:.3f}",
        "-ac", "2", "-ar", "48000", "-c:a", "pcm_s16le",
        str(out_wav),
    ]
    proc = run_cmd(cmd, timeout=180)
    if proc.returncode != 0 or not out_wav.exists():
        return {"ok": False, "error": proc.stderr.strip(), "missing_assets": missing_assets}

    return {
        "ok": True,
        "mixed_wav": str(out_wav),
        "music_used": str(music_path) if music_path else None,
        "sfx_count": len(sfx_events),
        "missing_assets": missing_assets,
        "has_voice": has_voice,
    }
