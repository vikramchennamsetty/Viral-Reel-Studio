"""FFmpeg-based vertical MP4 renderer optimized for 8 GB RAM CPU environments."""

from __future__ import annotations

import datetime as dt
import sys
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import (  # noqa: E402
    DATA_ROOT,
    check_system_resources,
    get_export_dir,
    get_ffmpeg_bin,
    get_logger,
    load_settings,
    run_cmd,
)

logger = get_logger("render")


def unique_output_path(folder: Path, base_stem: str, ext: str = ".mp4", overwrite: bool = False) -> Path:
    """Return a non-colliding output file path unless overwrite=True."""
    folder.mkdir(parents=True, exist_ok=True)
    candidate = folder / f"{base_stem}{ext}"
    if overwrite or not candidate.exists():
        return candidate
    stamp = dt.datetime.now().strftime("%Y%m%d_%H%M%S")
    candidate = folder / f"{base_stem}_{stamp}{ext}"
    idx = 2
    while candidate.exists():
        candidate = folder / f"{base_stem}_{stamp}_{idx}{ext}"
        idx += 1
    return candidate


def render_final_reel(
    job_id: str,
    video_spec: dict[str, Any],
    audio_wav_path: Path | None,
    target_fps: int,
    output_stem: str | None = None,
    overwrite: bool = False,
) -> dict[str, Any]:
    """Execute FFmpeg render to Export/Final/<name>.mp4 and optional Export/Preview/."""
    settings = load_settings()
    out_cfg = settings.get("output", {})
    sys_cfg = settings.get("system", {})

    res = check_system_resources()
    threads = int(sys_cfg.get("ffmpeg_threads", 2))
    if res["ram_available_mb"] < int(sys_cfg.get("min_free_ram_mb", 512)):
        logger.warning("Low available RAM (%.0f MB); forcing single-thread encoding.", res["ram_available_mb"])
        threads = 1

    final_dir = get_export_dir() / "Final"
    out_path = unique_output_path(final_dir, output_stem or job_id, ".mp4", overwrite=overwrite)
    ffmpeg = get_ffmpeg_bin()

    input_args = list(video_spec["input_args"])
    audio_idx = input_args.count("-i")

    if audio_wav_path and audio_wav_path.exists():
        input_args.extend(["-i", str(audio_wav_path)])
        audio_map = ["-map", f"{audio_idx}:a"]
    else:
        audio_map = ["-an"]

    cmd = [
        ffmpeg,
        "-y",
        "-hide_banner",
        "-loglevel",
        "warning",
        "-threads",
        str(threads),
        *input_args,
        "-filter_complex_script",
        str(video_spec["filter_script"]),
        "-map",
        video_spec["output_label"],
        *audio_map,
        "-c:v",
        str(out_cfg.get("video_codec", "libx264")),
        "-preset",
        str(out_cfg.get("video_preset", "veryfast")),
        "-crf",
        str(out_cfg.get("crf", 21)),
        "-pix_fmt",
        str(out_cfg.get("pixel_format", "yuv420p")),
        "-r",
        str(target_fps),
        "-c:a",
        str(out_cfg.get("audio_codec", "aac")),
        "-b:a",
        str(out_cfg.get("audio_bitrate", "192k")),
        "-ar",
        str(out_cfg.get("audio_sample_rate", 48000)),
        "-movflags",
        "+faststart",
        "-shortest",
        str(out_path),
    ]

    logger.info("Rendering final reel -> %s (fps=%d, threads=%d)", out_path.name, target_fps, threads)
    proc = run_cmd(cmd, cwd=DATA_ROOT, timeout=600)
    if proc.returncode != 0 or not out_path.exists():
        logger.error("FFmpeg render failed: %s", proc.stderr)
        return {"ok": False, "error": proc.stderr.strip(), "output_path": None}

    preview_path: Path | None = None
    if out_cfg.get("generate_preview", True):
        pw = int(out_cfg.get("preview_width", 540))
        ph = int(out_cfg.get("preview_height", 960))
        p_crf = int(out_cfg.get("preview_crf", 28))
        preview_path = unique_output_path(get_export_dir() / "Preview", f"{out_path.stem}_preview", ".mp4", overwrite=True)
        prev_cmd = [
            ffmpeg, "-y", "-hide_banner", "-loglevel", "error",
            "-threads", str(threads),
            "-i", str(out_path),
            "-vf", f"scale={pw}:{ph}:flags=bilinear",
            "-c:v", "libx264", "-preset", "ultrafast", "-crf", str(p_crf),
            "-c:a", "aac", "-b:a", "96k",
            str(preview_path),
        ]
        prev_proc = run_cmd(prev_cmd, cwd=DATA_ROOT, timeout=180)
        if prev_proc.returncode != 0:
            preview_path = None

    return {
        "ok": True,
        "output_path": str(out_path),
        "preview_path": str(preview_path) if preview_path else None,
        "ffmpeg_warnings": proc.stderr.strip(),
    }
