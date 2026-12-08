"""Comprehensive technical QC, A/V sync checks, and preview frame extraction."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

import cv2
import numpy as np

from app.common import (
    OUTPUT_DIR,
    ffprobe_inspect,
    get_ffmpeg_bin,
    get_logger,
    load_settings,
    run_cmd,
)

logger = get_logger("qc")


def _analyze_audio_levels(mp4_path: Path) -> dict[str, Any]:
    ffmpeg = get_ffmpeg_bin()
    proc = run_cmd(
        [ffmpeg, "-hide_banner", "-i", str(mp4_path), "-vn", "-af", "volumedetect", "-f", "null", "-"],
        timeout=180,
    )
    mean_db = None
    max_db = None
    m1 = re.search(r"mean_volume:\s*([-\d.]+)\s*dB", proc.stderr)
    m2 = re.search(r"max_volume:\s*([-\d.]+)\s*dB", proc.stderr)
    if m1:
        mean_db = float(m1.group(1))
    if m2:
        max_db = float(m2.group(1))
    return {"mean_volume_db": mean_db, "max_volume_db": max_db}


def _detect_black_frames(mp4_path: Path, max_black_sec: float = 0.8) -> dict[str, Any]:
    ffmpeg = get_ffmpeg_bin()
    proc = run_cmd(
        [ffmpeg, "-hide_banner", "-i", str(mp4_path), "-vf", "blackdetect=d=0.4:pix_th=0.10", "-an", "-f", "null", "-"],
        timeout=180,
    )
    segs = []
    for line in proc.stderr.splitlines():
        m = re.search(r"black_start:([0-9.]+)\s+black_end:([0-9.]+)\s+black_duration:([0-9.]+)", line)
        if m:
            segs.append({"start": float(m.group(1)), "end": float(m.group(2)), "duration": float(m.group(3))})
    bad = [s for s in segs if s["duration"] > max_black_sec]
    return {"passed": len(bad) == 0, "black_segments": segs, "excessive_black_segments": bad}


def _check_av_decode(mp4_path: Path) -> dict[str, Any]:
    ffmpeg = get_ffmpeg_bin()
    v_proc = run_cmd([ffmpeg, "-v", "error", "-i", str(mp4_path), "-map", "0:v:0", "-f", "null", "-"], timeout=180)
    a_proc = run_cmd([ffmpeg, "-v", "error", "-i", str(mp4_path), "-map", "0:a:0", "-f", "null", "-"], timeout=180)
    v_errs = [ln.strip() for ln in v_proc.stderr.splitlines() if ln.strip()]
    a_errs = [ln.strip() for ln in a_proc.stderr.splitlines() if ln.strip()]
    return {
        "video_decode_ok": v_proc.returncode == 0 and len(v_errs) == 0,
        "audio_decode_ok": a_proc.returncode == 0 and len(a_errs) == 0,
        "video_errors": v_errs,
        "audio_errors": a_errs,
    }


def extract_preview_frames(mp4_path: Path, project_id: str, count: int = 6, preview_base: Path | None = None) -> list[str]:
    cap = cv2.VideoCapture(str(mp4_path))
    if not cap.isOpened():
        return []
    total = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
    if total <= 0:
        cap.release()
        return []
    out_dir = (preview_base or (OUTPUT_DIR / "Preview")) / f"{project_id}_qc_frames"
    out_dir.mkdir(parents=True, exist_ok=True)
    indices = np.linspace(min(total - 1, 15), max(0, total - 15), num=min(count, max(1, total)), dtype=int)
    saved: list[str] = []
    for i, f_idx in enumerate(indices):
        cap.set(cv2.CAP_PROP_POS_FRAMES, int(f_idx))
        ok, frame = cap.read()
        if not ok or frame is None:
            continue
        jpg = out_dir / f"qc_frame_{i+1}.jpg"
        cv2.imwrite(str(jpg), frame, [cv2.IMWRITE_JPEG_QUALITY, 88])
        saved.append(str(jpg))
    cap.release()
    return saved


def run_quality_control(
    project_id: str,
    mp4_path: Path,
    storyboard: dict[str, Any],
    subtitles_info: dict[str, Any],
    mixer_info: dict[str, Any],
    voice_duration_sec: float | None = None,
    min_duration_override: float | None = None,
    reports_dir: Path | None = None,
    preview_dir: Path | None = None,
    visual_info: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Validate final animated Reel MP4 and generate JSON + Markdown QC reports."""
    settings = load_settings()
    qc_cfg = settings.get("quality_check", {})

    if not mp4_path.exists() or mp4_path.stat().st_size < 10_000:
        return {
            "project_id": project_id,
            "automated_technical_status": "FAIL",
            "human_visual_review_status": "PENDING_HUMAN_VISUAL_REVIEW",
            "publish_ready": False,
            "error": "Output MP4 missing or too small.",
        }

    probe = ffprobe_inspect(mp4_path)
    audio_lvl = _analyze_audio_levels(mp4_path) if probe.get("has_audio") else {"mean_volume_db": None, "max_volume_db": None}
    black_chk = _detect_black_frames(mp4_path, max_black_sec=float(qc_cfg.get("max_black_segment_sec", 0.8)))
    dec_chk = _check_av_decode(mp4_path)
    frames = extract_preview_frames(mp4_path, project_id, count=int(qc_cfg.get("preview_frames_count", 6)), preview_base=preview_dir)

    min_d = float(min_duration_override if min_duration_override is not None else qc_cfg.get("min_duration_sec", 10.0))
    max_d = float(qc_cfg.get("max_duration_sec", 95.0))
    actual_dur = float(probe.get("duration", 0.0))

    cues = subtitles_info.get("cues", [])
    sub_timing_ok = bool(cues) and all(
        c["end"] > c["start"] and c["end"] <= actual_dur + 1.0 for c in cues
    )
    sub_margins_ok = (
        int(subtitles_info.get("safe_margin_bottom_px", 0)) >= 240
        and int(subtitles_info.get("safe_margin_horizontal_px", 0)) >= 60
    )

    narration_sync_ok = True
    if voice_duration_sec and voice_duration_sec > 0:
        narration_sync_ok = actual_dur >= (voice_duration_sec - 0.5) and abs(actual_dur - float(storyboard.get("estimated_duration_sec", actual_dur))) <= 2.5

    vis_scenes = (visual_info or {}).get("scenes", [])
    vis_ok = True
    if visual_info is not None:
        sc_count = len(storyboard.get("scenes", []))
        assets_exist = all(Path(vs.get("asset_path", "")).exists() for vs in vis_scenes) if vis_scenes else False
        unique_ok = int(visual_info.get("unique_prompt_count", 0)) == sc_count and sc_count > 0
        vis_ok = assets_exist and unique_ok

    max_db = audio_lvl.get("max_volume_db")
    mean_db = audio_lvl.get("mean_volume_db")
    checks = {
        "file_exists": True,
        "valid_duration": min_d <= actual_dur <= max_d,
        "valid_resolution": probe.get("width") == 1080 and probe.get("height") == 1920,
        "valid_frame_rate": 29.0 <= float(probe.get("fps", 0.0)) <= 31.0,
        "valid_video_codec": probe.get("video_codec") == "h264",
        "valid_audio_codec": probe.get("audio_codec") == "aac",
        "audio_present": bool(probe.get("has_audio")),
        "no_audio_clipping": (max_db is None) or (max_db <= float(qc_cfg.get("max_peak_db", -0.1)) + 0.15),
        "audio_audible": (mean_db is not None) and (mean_db >= float(qc_cfg.get("min_mean_db", -55.0))),
        "no_excessive_black_frames": black_chk["passed"],
        "video_decodes_cleanly": dec_chk["video_decode_ok"],
        "audio_decodes_cleanly": dec_chk["audio_decode_ok"],
        "narration_synchronized": narration_sync_ok,
        "subtitle_timing_valid": sub_timing_ok,
        "subtitle_safe_margins": sub_margins_ok,
        "music_and_sfx_mixed": bool(mixer_info.get("ok")),
        "scene_visuals_verified": vis_ok,
        "preview_frames_extracted": len(frames) > 0,
    }

    tech_pass = all(checks.values())
    report = {
        "project_id": project_id,
        "output_mp4": str(mp4_path),
        "duration_sec": actual_dur,
        "resolution": f"{probe.get('width')}x{probe.get('height')}",
        "fps": probe.get("fps"),
        "video_codec": probe.get("video_codec"),
        "audio_codec": probe.get("audio_codec"),
        "file_size_mb": round(mp4_path.stat().st_size / (1024 * 1024), 2),
        "automated_technical_status": "PASS" if tech_pass else "FAIL",
        "human_visual_review_status": "PENDING_HUMAN_VISUAL_REVIEW",
        "publish_ready": False, # Never true until human visual review confirms frames
        "checks": checks,
        "audio_levels": audio_lvl,
        "music_sfx_info": {
            "music_used": mixer_info.get("music_used"),
            "sfx_count": mixer_info.get("sfx_count"),
            "missing_assets": mixer_info.get("missing_assets", []),
        },
        "subtitle_info": {
            "alignment_mode": subtitles_info.get("alignment_mode"),
            "cue_count": len(cues),
        },
        "scene_visuals_info": {
            "manifest_path": (visual_info or {}).get("manifest_path"),
            "unique_prompt_count": (visual_info or {}).get("unique_prompt_count"),
            "unique_background_count": (visual_info or {}).get("unique_background_count"),
            "fallback_count": (visual_info or {}).get("fallback_count"),
        } if visual_info is not None else None,
        "black_frame_details": black_chk,
        "decode_details": dec_chk,
        "preview_frames": frames,
    }

    rep_dir = (reports_dir or (OUTPUT_DIR / "Reports")).resolve()
    rep_dir.mkdir(parents=True, exist_ok=True)
    json_path = rep_dir / f"{project_id}_qc_report.json"
    json_path.write_text(json.dumps(report, indent=2), encoding="utf-8")

    md_lines = [
        f"# Quality Report — `{project_id}`",
        "",
        f"- **Automated Technical Status**: `{report['automated_technical_status']}`",
        f"- **Human Visual Review**: `{report['human_visual_review_status']}`",
        f"- **Publish Ready**: `{report['publish_ready']}` (requires human frame review)",
        f"- **Output MP4**: `{mp4_path}` ({report['file_size_mb']} MB, {actual_dur}s, {report['resolution']} @ {report['fps']} FPS)",
        "",
        "## Checks",
        "",
    ]
    for k, v in checks.items():
        md_lines.append(f"- `{k}`: `{'PASS' if v else 'FAIL'}`")
    (rep_dir / f"{project_id}_qc_report.md").write_text("\n".join(md_lines) + "\n", encoding="utf-8")

    logger.info("QC report saved: %s (technical=%s)", json_path.name, report["automated_technical_status"])
    return report
