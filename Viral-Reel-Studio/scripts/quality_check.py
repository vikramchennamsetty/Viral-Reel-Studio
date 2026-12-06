"""Automated technical validation, audio/black-frame inspection, ASS safety check, and frame extraction."""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path
from typing import Any

import cv2
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from analyze_media import analyze_audio_ffmpeg  # noqa: E402
from common import (  # noqa: E402
    DATA_ROOT,
    ffprobe_inspect,
    get_export_dir,
    get_ffmpeg_bin,
    get_logger,
    load_settings,
    run_cmd,
)

logger = get_logger("quality_check")


def check_black_frames(video_path: Path, max_black_sec: float = 0.6) -> dict[str, Any]:
    """Run FFmpeg blackdetect to spot accidental black frames or blank segments."""
    cmd = [
        get_ffmpeg_bin(), "-hide_banner", "-i", str(video_path),
        "-vf", "blackdetect=d=0.3:pix_th=0.10",
        "-an", "-f", "null", "-",
    ]
    proc = run_cmd(cmd, timeout=180)
    segments: list[dict[str, float]] = []
    for line in proc.stderr.splitlines():
        m = re.search(r"black_start:([0-9.]+)\s+black_end:([0-9.]+)\s+black_duration:([0-9.]+)", line)
        if m:
            segments.append(
                {"start": float(m.group(1)), "end": float(m.group(2)), "duration": float(m.group(3))}
            )
    bad = [s for s in segments if s["duration"] > max_black_sec]
    return {"passed": len(bad) == 0, "black_segments": segments, "excessive_black_segments": bad}


def check_decode_integrity(video_path: Path) -> dict[str, Any]:
    """Decode every frame to null to verify zero corrupt packets/streams."""
    cmd = [get_ffmpeg_bin(), "-v", "error", "-i", str(video_path), "-f", "null", "-"]
    proc = run_cmd(cmd, timeout=180)
    err_lines = [ln.strip() for ln in proc.stderr.splitlines() if ln.strip()]
    return {"passed": proc.returncode == 0 and len(err_lines) == 0, "decode_errors": err_lines}


def check_ass_captions(ass_path: Path | None, settings: dict[str, Any]) -> dict[str, Any]:
    """Verify ASS subtitle resolution, safe margins, and dialogue sanity."""
    if not ass_path or not ass_path.exists():
        return {"present": False, "passed": True, "notes": "No captions generated (no speech/text)."}

    text = ass_path.read_text(encoding="utf-8", errors="replace")
    rx = re.search(r"PlayResX:\s*(\d+)", text)
    ry = re.search(r"PlayResY:\s*(\d+)", text)
    play_x = int(rx.group(1)) if rx else 0
    play_y = int(ry.group(1)) if ry else 0

    style_line = next((ln for ln in text.splitlines() if ln.startswith("Style: Default,")), "")
    parts = style_line.split(",") if style_line else []
    margin_l = int(parts[19]) if len(parts) > 21 else 0
    margin_r = int(parts[20]) if len(parts) > 21 else 0
    margin_v = int(parts[21]) if len(parts) > 21 else 0

    dialogues = [ln for ln in text.splitlines() if ln.startswith("Dialogue:")]
    cap_cfg = settings.get("captions", {})
    safe_l = int(cap_cfg.get("safe_margin_left", 70))
    safe_r = int(cap_cfg.get("safe_margin_right", 70))
    safe_b = int(cap_cfg.get("safe_margin_bottom", 280))

    issues: list[str] = []
    if play_x != 1080 or play_y != 1920:
        issues.append(f"Unexpected ASS PlayRes {play_x}x{play_y}")
    if margin_l < safe_l - 10 or margin_r < safe_r - 10 or margin_v < safe_b - 20:
        issues.append(f"Unsafe caption margins L={margin_l}, R={margin_r}, V={margin_v}")
    if not dialogues:
        issues.append("ASS file contains 0 Dialogue events")

    return {
        "present": True,
        "passed": len(issues) == 0,
        "event_count": len(dialogues),
        "play_res": f"{play_x}x{play_y}",
        "margins": {"left": margin_l, "right": margin_r, "vertical": margin_v},
        "issues": issues,
    }


def extract_qc_frames(video_path: Path, job_id: str, count: int = 5) -> list[str]:
    """Extract representative frames from the rendered MP4 for visual inspection."""
    cap = cv2.VideoCapture(str(video_path))
    if not cap.isOpened():
        return []
    total = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
    if total <= 0:
        cap.release()
        return []

    out_dir = get_export_dir() / "Preview" / f"{job_id}_qc_frames"
    out_dir.mkdir(parents=True, exist_ok=True)

    # Sample ~0.4s in, 25%, 50%, 75%, and near end
    first_idx = min(total - 1, 12)
    last_idx = max(0, total - 10)
    indices = np.linspace(first_idx, last_idx, num=min(count, max(1, total)), dtype=int)
    saved: list[str] = []

    for i, f_idx in enumerate(indices):
        cap.set(cv2.CAP_PROP_POS_FRAMES, int(f_idx))
        ok, frame = cap.read()
        if not ok or frame is None:
            continue
        out_jpg = out_dir / f"qc_frame_{i+1}.jpg"
        cv2.imwrite(str(out_jpg), frame, [cv2.IMWRITE_JPEG_QUALITY, 88])
        try:
            saved.append(str(out_jpg.resolve().relative_to(DATA_ROOT).as_posix()))
        except ValueError:
            saved.append(str(out_jpg.as_posix()))

    cap.release()
    return saved


def run_quality_check(
    job_id: str,
    video_path: Path,
    ass_path: Path | None = None,
    expect_audio: bool = True,
) -> dict[str, Any]:
    """Execute complete technical validation + frame extraction for visual inspection."""
    settings = load_settings()
    qc_cfg = settings.get("quality_check", {})

    if not video_path.exists() or video_path.stat().st_size < 10_000:
        return {"passed": False, "error": "Output MP4 missing or too small", "output_path": str(video_path)}

    probe = ffprobe_inspect(video_path)
    black_chk = check_black_frames(video_path, max_black_sec=float(qc_cfg.get("max_black_segment_sec", 0.6)))
    decode_chk = check_decode_integrity(video_path)
    ass_chk = check_ass_captions(ass_path, settings)
    qc_frames = extract_qc_frames(video_path, job_id, count=int(qc_cfg.get("preview_frames_count", 5)))

    audio_chk: dict[str, Any] = {"present": probe.get("has_audio", False)}
    if probe.get("has_audio"):
        an = analyze_audio_ffmpeg(video_path, noise_db=-45.0, min_silence=float(qc_cfg.get("max_unintended_silence_sec", 3.5)))
        max_db = an.get("max_volume_db")
        mean_db = an.get("mean_volume_db")
        audio_chk.update(an)
        audio_chk["no_clipping"] = (max_db is None) or (max_db <= float(qc_cfg.get("max_peak_db", -0.1)) + 0.15)
        audio_chk["not_silent"] = (mean_db is not None) and (mean_db >= float(qc_cfg.get("min_mean_db", -55.0)))
        audio_chk["no_long_silence"] = len(an.get("silences", [])) == 0
    else:
        audio_chk["no_clipping"] = not expect_audio
        audio_chk["not_silent"] = not expect_audio
        audio_chk["no_long_silence"] = not expect_audio

    exp_w = int(qc_cfg.get("expected_width", 1080))
    exp_h = int(qc_cfg.get("expected_height", 1920))
    min_d = float(qc_cfg.get("min_duration_sec", 5.0))
    max_d = float(qc_cfg.get("max_duration_sec", 60.0))

    checks = {
        "file_exists": True,
        "valid_resolution": probe.get("width") == exp_w and probe.get("height") == exp_h,
        "valid_duration": min_d <= probe.get("duration", 0.0) <= max_d,
        "valid_video_codec": probe.get("video_codec") == "h264",
        "valid_audio_codec": (probe.get("audio_codec") == "aac") if expect_audio else True,
        "audio_present": probe.get("has_audio", False) if expect_audio else True,
        "no_audio_clipping": audio_chk.get("no_clipping", True),
        "audio_audible": audio_chk.get("not_silent", True) if expect_audio else True,
        "no_excessive_black_frames": black_chk["passed"],
        "stream_decodes_cleanly": decode_chk["passed"],
        "captions_safe": ass_chk["passed"],
        "preview_frames_extracted": len(qc_frames) > 0,
    }

    human_review_items: list[str] = []
    if not audio_chk.get("no_long_silence", True):
        human_review_items.append("Long silent gap detected; verify intentional pause vs dead air.")
    human_review_items.append("Inspect extracted QC preview frames to confirm visual framing and caption readability.")

    all_tech_passed = all(checks.values())
    report = {
        "job_id": job_id,
        "output_location": str(video_path),
        "duration_sec": probe.get("duration"),
        "resolution": f"{probe.get('width')}x{probe.get('height')}",
        "fps": probe.get("fps"),
        "video_codec": probe.get("video_codec"),
        "audio_codec": probe.get("audio_codec"),
        "file_size_mb": round(video_path.stat().st_size / (1024 * 1024), 2),
        "technical_validation_passed": all_tech_passed,
        "visual_inspection_status": "PENDING_HUMAN_OR_AGENT_REVIEW",
        "checks": checks,
        "audio_details": audio_chk,
        "black_frame_details": black_chk,
        "decode_details": decode_chk,
        "caption_details": ass_chk,
        "qc_frames": qc_frames,
        "known_issues_requiring_review": human_review_items,
    }

    proj_dir = get_export_dir() / "Project_Files"
    proj_dir.mkdir(parents=True, exist_ok=True)
    json_path = proj_dir / f"{job_id}_quality_report.json"
    md_path = proj_dir / f"{job_id}_quality_report.md"
    json_path.write_text(json.dumps(report, indent=2), encoding="utf-8")

    md_lines = [
        f"# Quality Report — `{job_id}`",
        "",
        f"- **Output**: `{video_path}`",
        f"- **Duration**: `{report['duration_sec']}s`",
        f"- **Resolution**: `{report['resolution']}` @ `{report['fps']} FPS`",
        f"- **Codecs**: Video `{report['video_codec']}`, Audio `{report['audio_codec']}`",
        f"- **Size**: `{report['file_size_mb']} MB`",
        f"- **Technical Validation**: `{'PASS' if all_tech_passed else 'FAIL'}`",
        f"- **Visual Inspection**: `{report['visual_inspection_status']}`",
        "",
        "## Technical Checks",
        "",
    ]
    for k, v in checks.items():
        md_lines.append(f"- `{k}`: `{'PASS' if v else 'FAIL'}`")
    md_lines.extend(["", "## Extracted QC Frames", ""])
    for fp in qc_frames:
        md_lines.append(f"- `{fp}`")
    md_lines.extend(["", "## Notes for Review", ""])
    for note in human_review_items:
        md_lines.append(f"- {note}")
    md_path.write_text("\n".join(md_lines) + "\n", encoding="utf-8")

    logger.info("QC report saved: %s (tech_pass=%s)", json_path.name, all_tech_passed)
    return report


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("Usage: quality_check.py <mp4_path> [ass_path]")
        sys.exit(1)
    mp4 = Path(sys.argv[1])
    ass = Path(sys.argv[2]) if len(sys.argv) > 2 else None
    rep = run_quality_check(mp4.stem, mp4, ass)
    print(json.dumps(rep, indent=2))
    if not rep.get("technical_validation_passed"):
        sys.exit(1)
