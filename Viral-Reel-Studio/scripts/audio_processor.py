"""Audio extraction, speech cleanup, music ducking, loudness normalization, and anti-clipping."""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import (  # noqa: E402
    AUDIO_EXTS,
    get_assets_dir,
    get_export_dir,
    get_ffmpeg_bin,
    get_logger,
    get_temp_dir,
    list_media_files,
    load_audio_config,
    load_settings,
    run_cmd,
)

logger = get_logger("audio_processor")


def prepare_mixed_audio(
    job_id: str,
    edit_plan: dict[str, Any],
    has_speech: bool = True,
) -> Path | None:
    """Build a clean, normalized 48kHz stereo WAV track matching edit_plan duration."""
    audio_cfg = load_audio_config()
    settings = load_settings()
    threads = int(settings.get("system", {}).get("ffmpeg_threads", 2))

    total_dur = max(0.5, float(edit_plan.get("target_duration", 30.0)))
    clips = edit_plan.get("clips", [])
    primary_audio = edit_plan.get("primary_audio_path")
    style_audio = edit_plan.get("style", {}).get("audio", {})

    ffmpeg = get_ffmpeg_bin()
    cache_dir = get_temp_dir()
    cache_dir.mkdir(parents=True, exist_ok=True)
    voice_wav = cache_dir / f"{job_id}_voice.wav"
    final_wav = cache_dir / f"{job_id}_mixed_audio.wav"

    # Step 1: Assemble primary dialogue / source audio track
    has_primary_signal = False
    if primary_audio and Path(primary_audio).exists():
        cmd = [
            ffmpeg, "-y", "-hide_banner", "-loglevel", "error",
            "-threads", str(threads),
            "-i", str(primary_audio),
            "-t", f"{total_dur:.3f}",
            "-vn", "-ac", "2", "-ar", "48000", "-c:a", "pcm_s16le",
            str(voice_wav),
        ]
        proc = run_cmd(cmd, timeout=180)
        has_primary_signal = proc.returncode == 0 and voice_wav.exists()
    elif clips:
        input_args: list[str] = []
        filter_parts: list[str] = []
        a_labels: list[str] = []
        for idx, c in enumerate(clips):
            dur = max(0.3, float(c["duration"]))
            if c.get("has_source_audio") and c.get("source_type") == "video":
                input_args.extend(["-ss", f"{float(c['start']):.3f}", "-t", f"{dur:.3f}", "-i", str(c["path"])])
                filter_parts.append(
                    f"[{idx}:a]asetpts=PTS-STARTPTS,aresample=48000,aformat=channel_layouts=stereo[a{idx}]"
                )
                has_primary_signal = True
            else:
                input_args.extend(["-f", "lavfi", "-t", f"{dur:.3f}", "-i", "anullsrc=channel_layout=stereo:sample_rate=48000"])
                filter_parts.append(f"[{idx}:a]aresample=48000[a{idx}]")
            a_labels.append(f"[a{idx}]")

        filter_parts.append(f"{''.join(a_labels)}concat=n={len(a_labels)}:v=0:a=1[a_cat]")
        fg_audio = get_export_dir() / "Project_Files" / f"{job_id}_audio_concat_fg.txt"
        fg_audio.parent.mkdir(parents=True, exist_ok=True)
        fg_audio.write_text(";\n".join(filter_parts), encoding="utf-8")

        cmd = [
            ffmpeg, "-y", "-hide_banner", "-loglevel", "error",
            "-threads", str(threads),
            *input_args,
            "-filter_complex_script", str(fg_audio),
            "-map", "[a_cat]",
            "-ac", "2", "-ar", "48000", "-c:a", "pcm_s16le",
            str(voice_wav),
        ]
        proc = run_cmd(cmd, timeout=180)
        if proc.returncode != 0:
            logger.warning("Audio concat failed (%s); falling back to silent track.", proc.stderr.strip())
            has_primary_signal = False

    if not voice_wav.exists():
        # Create clean silent base bed
        run_cmd(
            [
                ffmpeg, "-y", "-hide_banner", "-loglevel", "error",
                "-f", "lavfi", "-t", f"{total_dur:.3f}",
                "-i", "anullsrc=channel_layout=stereo:sample_rate=48000",
                "-c:a", "pcm_s16le", str(voice_wav),
            ],
            timeout=60,
        )

    # Step 2: Speech cleanup filter chain
    sp_cfg = audio_cfg.get("speech_cleanup", {})
    speech_filters = [
        f"highpass=f={int(sp_cfg.get('highpass_hz', 80))}",
        f"lowpass=f={int(sp_cfg.get('lowpass_hz', 15000))}",
    ]
    if has_primary_signal and has_speech and sp_cfg.get("denoise_enabled", True):
        nf = float(sp_cfg.get("denoise_noise_floor_db", -25))
        speech_filters.append(f"afftdn=nf={nf}")
    if has_primary_signal and sp_cfg.get("compress_speech", True):
        speech_filters.append("acompressor=threshold=-20dB:ratio=3:attack=15:release=180")

    # Step 3: Check Assets/Music for optional background music + ducking
    music_cfg = audio_cfg.get("music", {})
    music_files = list_media_files(get_assets_dir() / "Music", AUDIO_EXTS) if music_cfg.get("auto_select_from_assets", True) else []
    music_intensity = float(style_audio.get("music_intensity", music_cfg.get("default_volume", 0.22)))

    norm_cfg = audio_cfg.get("normalization", {})
    safety_cfg = audio_cfg.get("safety", {})
    lufs = float(norm_cfg.get("target_lufs", -14.0))
    tp = float(norm_cfg.get("true_peak_db", -1.5))
    lra = float(norm_cfg.get("lra", 11.0))
    lim = float(safety_cfg.get("limiter_limit", 0.94))

    post_chain: list[str] = []
    if norm_cfg.get("enabled", True) and (has_primary_signal or music_files):
        post_chain.append(f"loudnorm=I={lufs}:TP={tp}:LRA={lra}")
    if safety_cfg.get("limiter_enabled", True):
        post_chain.append(f"alimiter=limit={lim}")
    post_str = ",".join(post_chain) if post_chain else "anull"

    if music_files and music_intensity > 0.0:
        music_path = music_files[0]
        fade_in = float(music_cfg.get("fade_in_sec", 0.6))
        fade_out = float(music_cfg.get("fade_out_sec", 1.2))
        fade_out_st = max(0.0, total_dur - fade_out)

        if has_primary_signal and music_cfg.get("ducking_enabled", True):
            thresh = float(music_cfg.get("ducking_threshold", 0.03))
            ratio = float(music_cfg.get("ducking_ratio", 6.0))
            atk = float(music_cfg.get("ducking_attack_ms", 20))
            rel = float(music_cfg.get("ducking_release_ms", 250))
            fg = (
                f"[0:a]{','.join(speech_filters)},asplit=2[sp_main][sp_sc];"
                f"[1:a]aresample=48000,aformat=channel_layouts=stereo,"
                f"volume={music_intensity:.2f},"
                f"afade=t=in:st=0:d={fade_in:.2f},"
                f"afade=t=out:st={fade_out_st:.2f}:d={fade_out:.2f}[mus];"
                f"[mus][sp_sc]sidechaincompress=threshold={thresh}:ratio={ratio}:attack={atk}:release={rel}[mus_duck];"
                f"[sp_main][mus_duck]amix=inputs=2:duration=first:dropout_transition=2,{post_str}[a_out]"
            )
        else:
            fg = (
                f"[0:a]{','.join(speech_filters)}[sp_main];"
                f"[1:a]aresample=48000,aformat=channel_layouts=stereo,"
                f"volume={max(music_intensity, 0.35):.2f},"
                f"afade=t=in:st=0:d={fade_in:.2f},"
                f"afade=t=out:st={fade_out_st:.2f}:d={fade_out:.2f}[mus];"
                f"[sp_main][mus]amix=inputs=2:duration=first:dropout_transition=2,{post_str}[a_out]"
            )

        cmd = [
            ffmpeg, "-y", "-hide_banner", "-loglevel", "error",
            "-threads", str(threads),
            "-i", str(voice_wav),
            "-stream_loop", "-1", "-t", f"{total_dur:.3f}", "-i", str(music_path),
            "-filter_complex", fg,
            "-map", "[a_out]",
            "-ac", "2", "-ar", "48000", "-c:a", "pcm_s16le",
            str(final_wav),
        ]
    else:
        fg = f"[0:a]{','.join(speech_filters)},{post_str}[a_out]"
        cmd = [
            ffmpeg, "-y", "-hide_banner", "-loglevel", "error",
            "-threads", str(threads),
            "-i", str(voice_wav),
            "-filter_complex", fg,
            "-map", "[a_out]",
            "-ac", "2", "-ar", "48000", "-c:a", "pcm_s16le",
            str(final_wav),
        ]

    proc = run_cmd(cmd, timeout=180)
    if voice_wav.exists():
        voice_wav.unlink(missing_ok=True)
    if proc.returncode != 0 or not final_wav.exists():
        logger.error("Audio processing failed: %s", proc.stderr.strip())
        return None

    logger.info("Mixed audio ready: %s", final_wav.name)
    return final_wav
