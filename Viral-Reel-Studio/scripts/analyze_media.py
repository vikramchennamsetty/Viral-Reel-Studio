"""Automated media inspection: FFprobe metadata, OpenCV frame analysis, scene detection, silence/volume."""

from __future__ import annotations

import hashlib
import json
import re
import sys
from pathlib import Path
from typing import Any

import cv2
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import (  # noqa: E402
    DATA_ROOT,
    ffprobe_inspect,
    get_export_dir,
    get_ffmpeg_bin,
    get_logger,
    load_settings,
    run_cmd,
    scan_raw_footage,
)

logger = get_logger("analyze_media")


def _file_sha256_head(path: Path, chunk_bytes: int = 1024 * 1024) -> str:
    """Fast content fingerprint using first+last 1MB + size to spot exact duplicates."""
    size = path.stat().st_size
    h = hashlib.sha256()
    h.update(str(size).encode("utf-8"))
    with path.open("rb") as fh:
        h.update(fh.read(chunk_bytes))
        if size > chunk_bytes:
            fh.seek(max(0, size - chunk_bytes))
            h.update(fh.read(chunk_bytes))
    return h.hexdigest()[:16]


def detect_scenes_ffmpeg(video_path: Path, threshold: float = 0.28, duration: float = 0.0) -> list[dict[str, float]]:
    """Detect scene boundaries using FFmpeg scene change filter."""
    cmd = [
        get_ffmpeg_bin(),
        "-hide_banner",
        "-i",
        str(video_path),
        "-vf",
        f"select='gt(scene,{threshold})',showinfo",
        "-f",
        "null",
        "-",
    ]
    proc = run_cmd(cmd, timeout=180)
    timestamps = [0.0]
    for line in proc.stderr.splitlines():
        m = re.search(r"pts_time:([0-9]+(?:\.[0-9]+)?)", line)
        if m:
            ts = round(float(m.group(1)), 3)
            if ts - timestamps[-1] >= 0.8:
                timestamps.append(ts)

    if duration > 0 and (duration - timestamps[-1]) >= 0.5:
        timestamps.append(round(duration, 3))
    elif len(timestamps) == 1 and duration > 0:
        timestamps.append(round(duration, 3))

    scenes: list[dict[str, float]] = []
    for idx in range(len(timestamps) - 1):
        start = timestamps[idx]
        end = timestamps[idx + 1]
        if end - start >= 0.4:
            scenes.append({"start": start, "end": end, "duration": round(end - start, 3)})
    return scenes


def analyze_video_frames_cv2(
    video_path: Path,
    preview_dir: Path,
    num_samples: int = 5,
) -> dict[str, Any]:
    """Use OpenCV to sample representative frames, measure brightness, sharpness, motion, and letterbox."""
    cap = cv2.VideoCapture(str(video_path))
    if not cap.isOpened():
        return {"ok": False, "error": "OpenCV failed to open video"}

    total_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
    fps = float(cap.get(cv2.CAP_PROP_FPS) or 30.0)
    if total_frames <= 0:
        cap.release()
        return {"ok": False, "error": "Empty video frame count"}

    indices = np.linspace(0, max(0, total_frames - 1), num=min(num_samples, total_frames), dtype=int)
    preview_dir.mkdir(parents=True, exist_ok=True)

    brightness_vals: list[float] = []
    saturation_vals: list[float] = []
    sharpness_vals: list[float] = []
    motion_vals: list[float] = []
    saved_frames: list[str] = []
    black_bars_detected = False

    prev_gray = None
    for i, frame_idx in enumerate(indices):
        cap.set(cv2.CAP_PROP_POS_FRAMES, int(frame_idx))
        ok, frame = cap.read()
        if not ok or frame is None:
            continue

        # Downscale for low-RAM analysis
        h, w = frame.shape[:2]
        scale = min(1.0, 480.0 / max(w, h))
        small = cv2.resize(frame, (max(16, int(w * scale)), max(16, int(h * scale))))

        hsv = cv2.cvtColor(small, cv2.COLOR_BGR2HSV)
        gray = cv2.cvtColor(small, cv2.COLOR_BGR2GRAY)

        brightness_vals.append(float(np.mean(hsv[:, :, 2]) / 255.0))
        saturation_vals.append(float(np.mean(hsv[:, :, 1]) / 255.0))
        sharpness_vals.append(float(cv2.Laplacian(gray, cv2.CV_64F).var()))

        # Check top/bottom 8% rows for dark letterbox bars
        sh = gray.shape[0]
        top_band = float(np.mean(gray[: max(2, int(sh * 0.08)), :]))
        bot_band = float(np.mean(gray[sh - max(2, int(sh * 0.08)) :, :]))
        mid_band = float(np.mean(gray[int(sh * 0.25) : int(sh * 0.75), :]))
        if top_band < 14 and bot_band < 14 and mid_band > 28:
            black_bars_detected = True

        if prev_gray is not None:
            diff = cv2.absdiff(prev_gray, gray)
            motion_vals.append(float(np.mean(diff) / 255.0))
        prev_gray = gray

        # Save representative frame JPEG
        out_jpg = preview_dir / f"{video_path.stem}_frame_{i+1}.jpg"
        cv2.imwrite(str(out_jpg), frame, [cv2.IMWRITE_JPEG_QUALITY, 82])
        try:
            saved_frames.append(str(out_jpg.resolve().relative_to(DATA_ROOT).as_posix()))
        except ValueError:
            saved_frames.append(str(out_jpg.as_posix()))

    cap.release()
    return {
        "ok": True,
        "total_frames": total_frames,
        "fps_cv2": round(fps, 3),
        "avg_brightness": round(float(np.mean(brightness_vals)) if brightness_vals else 0.0, 3),
        "avg_saturation": round(float(np.mean(saturation_vals)) if saturation_vals else 0.0, 3),
        "avg_sharpness": round(float(np.mean(sharpness_vals)) if sharpness_vals else 0.0, 2),
        "avg_motion": round(float(np.mean(motion_vals)) if motion_vals else 0.0, 4),
        "letterbox_detected": black_bars_detected,
        "is_mostly_black": bool(brightness_vals and max(brightness_vals) < 0.04),
        "representative_frames": saved_frames,
    }


def analyze_audio_ffmpeg(media_path: Path, noise_db: float = -35.0, min_silence: float = 0.45) -> dict[str, Any]:
    """Measure volume levels and detect silence/speech segments via FFmpeg."""
    vol_cmd = [
        get_ffmpeg_bin(),
        "-hide_banner",
        "-i",
        str(media_path),
        "-vn",
        "-af",
        f"volumedetect,silencedetect=noise={noise_db}dB:d={min_silence}",
        "-f",
        "null",
        "-",
    ]
    proc = run_cmd(vol_cmd, timeout=180)
    stderr = proc.stderr

    mean_vol = None
    max_vol = None
    m_mean = re.search(r"mean_volume:\s*([-\d.]+)\s*dB", stderr)
    m_max = re.search(r"max_volume:\s*([-\d.]+)\s*dB", stderr)
    if m_mean:
        mean_vol = float(m_mean.group(1))
    if m_max:
        max_vol = float(m_max.group(1))

    silences: list[dict[str, float]] = []
    cur_start: float | None = None
    for line in stderr.splitlines():
        ms = re.search(r"silence_start:\s*([-\d.]+)", line)
        if ms:
            cur_start = max(0.0, float(ms.group(1)))
        me = re.search(r"silence_end:\s*([-\d.]+)\s*\|\s*silence_duration:\s*([-\d.]+)", line)
        if me:
            end = float(me.group(1))
            dur = float(me.group(2))
            start = cur_start if cur_start is not None else max(0.0, end - dur)
            silences.append({"start": round(start, 3), "end": round(end, 3), "duration": round(dur, 3)})
            cur_start = None

    return {
        "mean_volume_db": mean_vol,
        "max_volume_db": max_vol,
        "silences": silences,
        "is_silent_track": mean_vol is not None and mean_vol <= -70.0,
    }


def analyze_all_media(
    media_paths: dict[str, list[Path]] | None = None,
    job_id: str = "media_scan",
) -> dict[str, Any]:
    """Inspect all discovered raw media and write a metadata JSON report."""
    settings = load_settings()
    an_cfg = settings.get("analysis", {})
    sources = media_paths if media_paths is not None else scan_raw_footage()

    preview_dir = get_export_dir() / "Preview" / f"{job_id}_analysis"
    seen_hashes: dict[str, str] = {}
    duplicates: list[dict[str, str]] = []
    unusable: list[dict[str, str]] = []

    video_reports: list[dict[str, Any]] = []
    for vp in sources.get("videos", []):
        fp = _file_sha256_head(vp)
        if fp in seen_hashes:
            duplicates.append({"file": str(vp), "duplicate_of": seen_hashes[fp]})
        else:
            seen_hashes[fp] = str(vp)

        probe = ffprobe_inspect(vp)
        if not probe.get("valid") or not probe.get("has_video") or probe.get("duration", 0) <= 0.2:
            unusable.append({"file": str(vp), "reason": probe.get("error", "Invalid or empty video")})
            continue

        scenes = detect_scenes_ffmpeg(
            vp,
            threshold=float(an_cfg.get("scene_threshold", 0.28)),
            duration=probe["duration"],
        )
        cv_info = analyze_video_frames_cv2(
            vp,
            preview_dir=preview_dir,
            num_samples=int(an_cfg.get("representative_frames_per_video", 5)),
        )
        audio_info = (
            analyze_audio_ffmpeg(
                vp,
                noise_db=float(an_cfg.get("silence_noise_db", -35.0)),
                min_silence=float(an_cfg.get("silence_min_duration", 0.45)),
            )
            if probe.get("has_audio")
            else {"mean_volume_db": None, "max_volume_db": None, "silences": [], "is_silent_track": True}
        )

        video_reports.append(
            {
                **probe,
                "fingerprint": fp,
                "scenes": scenes,
                "visual_analysis": cv_info,
                "audio_analysis": audio_info,
            }
        )

    audio_reports: list[dict[str, Any]] = []
    for ap in sources.get("audio", []):
        fp = _file_sha256_head(ap)
        if fp in seen_hashes:
            duplicates.append({"file": str(ap), "duplicate_of": seen_hashes[fp]})
        else:
            seen_hashes[fp] = str(ap)

        probe = ffprobe_inspect(ap)
        if not probe.get("valid") or not probe.get("has_audio") or probe.get("duration", 0) <= 0.2:
            unusable.append({"file": str(ap), "reason": probe.get("error", "Invalid or empty audio")})
            continue

        audio_info = analyze_audio_ffmpeg(
            ap,
            noise_db=float(an_cfg.get("silence_noise_db", -35.0)),
            min_silence=float(an_cfg.get("silence_min_duration", 0.45)),
        )
        audio_reports.append({**probe, "fingerprint": fp, "audio_analysis": audio_info})

    image_reports: list[dict[str, Any]] = []
    for ip in sources.get("images", []):
        img = cv2.imread(str(ip))
        if img is None:
            unusable.append({"file": str(ip), "reason": "Unreadable image"})
            continue
        h, w = img.shape[:2]
        image_reports.append({"path": str(ip), "name": ip.name, "width": w, "height": h, "valid": True})

    scripts = [
        {"path": str(sp), "name": sp.name, "content": sp.read_text(encoding="utf-8", errors="replace").strip()}
        for sp in sources.get("scripts", [])
    ]
    topics = [
        {"path": str(tp), "name": tp.name, "content": tp.read_text(encoding="utf-8", errors="replace").strip()}
        for tp in sources.get("topics", [])
    ]

    report = {
        "job_id": job_id,
        "videos": video_reports,
        "audio": audio_reports,
        "images": image_reports,
        "scripts": scripts,
        "topics": topics,
        "duplicates": duplicates,
        "unusable": unusable,
    }
    out_path = get_export_dir() / "Project_Files" / f"{job_id}_media_metadata.json"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(report, indent=2), encoding="utf-8")
    logger.info("Media analysis saved to %s (%d videos, %d audio, %d images)", out_path, len(video_reports), len(audio_reports), len(image_reports))
    return report


if __name__ == "__main__":
    jid = sys.argv[1] if len(sys.argv) > 1 else "manual_scan"
    res = analyze_all_media(job_id=jid)
    print(json.dumps({"job_id": jid, "videos": len(res["videos"]), "audio": len(res["audio"]), "images": len(res["images"]), "unusable": res["unusable"]}, indent=2))
