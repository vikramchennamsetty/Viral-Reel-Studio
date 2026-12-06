"""Analyze reference videos/images in Style_Reference/ and update Style_Reference/STYLE.md."""

from __future__ import annotations

import datetime as dt
import json
import sys
from pathlib import Path
from typing import Any

import cv2
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from analyze_media import analyze_video_frames_cv2, detect_scenes_ffmpeg  # noqa: E402
from common import (  # noqa: E402
    IMAGE_EXTS,
    VIDEO_EXTS,
    ffprobe_inspect,
    get_export_dir,
    get_logger,
    get_style_ref_dir,
    list_media_files,
)

logger = get_logger("style_analyzer")


def analyze_style_references() -> dict[str, Any]:
    """Inspect reference videos/images and extract non-identifying editing metrics."""
    ref_dir = get_style_ref_dir()
    ref_vid_dir = ref_dir / "Reference_Videos"
    ref_img_dir = ref_dir / "Reference_Images"
    ref_videos = list_media_files(ref_vid_dir, VIDEO_EXTS)
    ref_images = list_media_files(ref_img_dir, IMAGE_EXTS)

    if not ref_videos and not ref_images:
        result = {
            "analyzed_at": dt.datetime.now(dt.timezone.utc).isoformat(),
            "reference_videos_count": 0,
            "reference_images_count": 0,
            "status": "no_references_using_default",
            "derived_preset": "CINEMATIC",
            "metrics": {
                "avg_shot_duration_sec": 3.0,
                "estimated_cuts_per_minute": 20.0,
                "avg_motion_score": 0.0,
                "avg_brightness": 0.5,
                "avg_saturation": 1.08,
                "letterbox_detected": False,
                "dominant_aspect_ratio": "9:16",
            },
        }
        _write_style_ref_md(result)
        return result

    shot_durations: list[float] = []
    motion_scores: list[float] = []
    brightness_scores: list[float] = []
    saturation_scores: list[float] = []
    letterbox_votes = 0

    preview_dir = get_export_dir() / "Preview" / "style_ref_analysis"
    for vp in ref_videos:
        probe = ffprobe_inspect(vp)
        if not probe.get("valid") or not probe.get("has_video"):
            continue
        scenes = detect_scenes_ffmpeg(vp, threshold=0.26, duration=probe["duration"])
        for sc in scenes:
            shot_durations.append(sc["duration"])
        cv_info = analyze_video_frames_cv2(vp, preview_dir=preview_dir, num_samples=4)
        if cv_info.get("ok"):
            motion_scores.append(cv_info["avg_motion"])
            brightness_scores.append(cv_info["avg_brightness"])
            saturation_scores.append(cv_info["avg_saturation"])
            if cv_info.get("letterbox_detected"):
                letterbox_votes += 1

    for ip in ref_images:
        img = cv2.imread(str(ip))
        if img is None:
            continue
        hsv = cv2.cvtColor(img, cv2.COLOR_BGR2HSV)
        brightness_scores.append(float(np.mean(hsv[:, :, 2]) / 255.0))
        saturation_scores.append(float(np.mean(hsv[:, :, 1]) / 255.0))

    avg_shot = round(float(np.mean(shot_durations)) if shot_durations else 3.0, 2)
    avg_shot = max(1.0, min(6.5, avg_shot))
    cuts_per_min = round(60.0 / avg_shot, 1)
    avg_motion = round(float(np.mean(motion_scores)) if motion_scores else 0.03, 4)
    avg_bright = round(float(np.mean(brightness_scores)) if brightness_scores else 0.5, 3)
    avg_sat = round(float(np.mean(saturation_scores)) if saturation_scores else 0.35, 3)
    letterbox = letterbox_votes > (len(ref_videos) / 2.0) if ref_videos else False

    if avg_shot <= 1.9:
        derived_preset = "FAST_PACED"
    elif letterbox or avg_shot >= 3.4:
        derived_preset = "MOVIE_EDIT"
    else:
        derived_preset = "CINEMATIC"

    result = {
        "analyzed_at": dt.datetime.now(dt.timezone.utc).isoformat(),
        "reference_videos_count": len(ref_videos),
        "reference_images_count": len(ref_images),
        "status": "analyzed",
        "derived_preset": derived_preset,
        "metrics": {
            "avg_shot_duration_sec": avg_shot,
            "estimated_cuts_per_minute": cuts_per_min,
            "avg_motion_score": avg_motion,
            "avg_brightness": avg_bright,
            "avg_saturation": round(0.95 + avg_sat * 0.4, 2),
            "letterbox_detected": letterbox,
            "dominant_aspect_ratio": "9:16",
        },
    }
    _write_style_ref_md(result)
    logger.info("Style analysis complete: preset=%s avg_shot=%.2fs", derived_preset, avg_shot)
    return result


def _write_style_ref_md(analysis: dict[str, Any]) -> None:
    import yaml

    yaml_text = yaml.safe_dump({"reference_analysis": analysis}, sort_keys=False)
    md = (
        "# Reference-Derived Style Profile\n\n"
        "> Auto-generated from `Style_Reference/Reference_Videos/` and `Style_Reference/Reference_Images/`.\n"
        "> Does not copy creator logos, watermarks, or identity—only pacing, motion, and color characteristics.\n"
        "> Note: `Viral-Reel-Studio/STYLE.md` takes precedence when `override_preset: true`.\n\n"
        f"```yaml\n{yaml_text}```\n"
    )
    style_ref_md = get_style_ref_dir() / "STYLE.md"
    style_ref_md.parent.mkdir(parents=True, exist_ok=True)
    style_ref_md.write_text(md, encoding="utf-8")


if __name__ == "__main__":
    res = analyze_style_references()
    print(json.dumps(res, indent=2))
