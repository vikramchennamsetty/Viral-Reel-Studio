"""Remotion headless composition renderer + FFmpeg final audio/video muxing."""

from __future__ import annotations

import datetime as dt
import json
import os
import shutil
import subprocess
from pathlib import Path
from typing import Any

from app.common import (
    OUTPUT_DIR,
    STUDIO_ROOT,
    TEMP_DIR,
    diagnose_browser,
    find_browser_executable,
    get_ffmpeg_bin,
    get_logger,
    load_settings,
    resolve_remotion_gl,
    run_cmd,
)

logger = get_logger("remotion_renderer")


def unique_output_path(folder: Path, base_stem: str, ext: str = ".mp4", overwrite: bool = False) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    candidate = folder / f"{base_stem}{ext}"
    if overwrite or not candidate.exists():
        return candidate
    stamp = dt.datetime.now(dt.timezone.utc).strftime("%Y%m%d_%H%M%S")
    candidate = folder / f"{base_stem}_{stamp}{ext}"
    idx = 2
    while candidate.exists():
        candidate = folder / f"{base_stem}_{stamp}_{idx}{ext}"
        idx += 1
    return candidate


def render_animated_reel(
    project_id: str,
    storyboard: dict[str, Any],
    subtitles_info: dict[str, Any],
    mixed_wav: Path,
    output_dir: Path | None = None,
    overwrite: bool = False,
    browser_executable: str | None = None,
) -> dict[str, Any]:
    """Render 1080x1920 Remotion composition and mux normalized/ducked/SFX FFmpeg audio."""
    settings = load_settings()
    rem_cfg = settings.get("remotion", {})
    vid_cfg = settings.get("video", {})

    node_bin = shutil.which("node")
    if not node_bin:
        return {"ok": False, "error": "Node.js executable not found on PATH."}
    if not (STUDIO_ROOT / "node_modules").exists():
        return {"ok": False, "error": f"Node dependencies missing in {STUDIO_ROOT / 'node_modules'}. Run npm install."}

    explicit_env = os.environ.get("ARS_BROWSER_EXECUTABLE")
    target_browser = browser_executable or find_browser_executable()
    if not target_browser:
        detail = (
            f"Explicit ARS_BROWSER_EXECUTABLE='{explicit_env}' is missing, non-executable, or an Ubuntu Snap stub."
            if explicit_env
            else "No usable Chrome/Chromium/Chrome-Headless-Shell browser found. Run scripts/install_remotion_browser.py."
        )
        logger.error(detail)
        return {"ok": False, "error": detail}

    diag = diagnose_browser(target_browser)
    logger.info(
        "Pre-render diagnostics | remotion=%s | browser=%s | exists=%s | version=%s | headless_ok=%s",
        diag["remotion_version"],
        diag["executable"],
        diag["exists"],
        diag["version"],
        diag["headless_launch_ok"],
    )
    if not diag["exists"] or diag["is_snap_stub"] or not diag["headless_launch_ok"]:
        err = f"Browser failed pre-render headless verification: {diag}"
        logger.error(err)
        return {"ok": False, "error": err, "browser_diagnostics": diag}
    browser = str(diag["executable"])

    gl_mode = resolve_remotion_gl(str(rem_cfg.get("gl", "auto")))
    concurrency = int(rem_cfg.get("concurrency", 1))
    crf = int(vid_cfg.get("crf", 21))

    props = {
        "project_id": project_id,
        "topic": storyboard["topic"],
        "category": storyboard["category"],
        "style": storyboard["style"],
        "hook": storyboard["hook"],
        "ending_cta": storyboard["ending_cta"],
        "estimated_duration_sec": storyboard["estimated_duration_sec"],
        "scenes": storyboard["scenes"],
        "subtitles": subtitles_info.get("cues", []),
    }

    job_tmp = TEMP_DIR / project_id
    job_tmp.mkdir(parents=True, exist_ok=True)
    props_path = job_tmp / f"{project_id}_props.json"
    silent_mp4 = job_tmp / f"{project_id}_video_only.mp4"
    props_path.write_text(json.dumps(props, indent=2), encoding="utf-8")

    cmd = [
        node_bin,
        str(STUDIO_ROOT / "render.mjs"),
        "--props", str(props_path),
        "--out", str(silent_mp4),
        "--concurrency", str(concurrency),
        "--gl", gl_mode,
        "--crf", str(crf),
        "--browser", browser,
    ]
    logger.info("Starting Remotion render (project=%s, gl=%s, concurrency=%d)", project_id, gl_mode, concurrency)
    proc = subprocess.Popen(
        cmd,
        cwd=str(STUDIO_ROOT),
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    out_lines: list[str] = []
    assert proc.stdout is not None
    for line in proc.stdout:
        ln = line.rstrip()
        if ln:
            out_lines.append(ln)
            logger.info(ln)
    rc = proc.wait(timeout=3600)
    combined_log = "\n".join(out_lines)
    if rc != 0 or not silent_mp4.exists():
        logger.error("Remotion render failed (rc=%d)", rc)
        return {
            "ok": False,
            "error": combined_log[-2000:],
            "remotion_stdout": combined_log[-1500:],
        }

    # Mux Remotion H.264 video with FFmpeg-mixed audio (AAC 192k 48kHz)
    final_folder = (output_dir or (OUTPUT_DIR / "Final")).resolve()
    final_mp4 = unique_output_path(final_folder, project_id, ".mp4", overwrite=overwrite)
    ffmpeg = get_ffmpeg_bin()
    mux_cmd = [
        ffmpeg, "-y", "-hide_banner", "-loglevel", "warning",
        "-i", str(silent_mp4),
        "-i", str(mixed_wav),
        "-map", "0:v:0",
        "-map", "1:a:0",
        "-c:v", "copy",
        "-c:a", str(vid_cfg.get("audio_codec", "aac")),
        "-b:a", str(vid_cfg.get("audio_bitrate", "192k")),
        "-ar", str(vid_cfg.get("sample_rate", 48000)),
        "-movflags", "+faststart",
        "-shortest",
        str(final_mp4),
    ]
    mux_proc = run_cmd(mux_cmd, cwd=STUDIO_ROOT, timeout=300)
    silent_mp4.unlink(missing_ok=True)
    if mux_proc.returncode != 0 or not final_mp4.exists():
        return {"ok": False, "error": f"FFmpeg audio mux failed: {mux_proc.stderr}"}

    return {
        "ok": True,
        "output_mp4": str(final_mp4),
        "props_path": str(props_path),
        "gl_mode": gl_mode,
        "browser": browser,
        "browser_diagnostics": diag,
        "remotion_log": combined_log[-1000:],
    }
