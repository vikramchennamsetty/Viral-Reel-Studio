"""Intelligent mode detection, job grouping, hook selection, and edit plan generation."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import get_export_dir, get_logger, load_settings, resolve_style_profile  # noqa: E402

logger = get_logger("select_clips")


def infer_content_mode(
    media_report: dict[str, Any],
    transcripts: dict[str, dict[str, Any]],
    preset_override: str | None = None,
) -> tuple[str, str]:
    """Determine editing mode and matching preset name from actual inputs."""
    videos = media_report.get("videos", [])
    audio = media_report.get("audio", [])
    images = media_report.get("images", [])
    scripts = media_report.get("scripts", [])
    topics = media_report.get("topics", [])

    if not videos and not audio and not images:
        if topics or scripts:
            return "TOPIC_BASED", preset_override or "STORYTELLING"
        return "EMPTY", preset_override or "CINEMATIC"

    if preset_override:
        preset = preset_override.upper()
        if preset in {"MOVIE_EDIT", "TALKING_HEAD", "MOTIVATIONAL", "STORYTELLING"}:
            return preset, preset

    # Check if any video has substantial speech
    total_vid_dur = sum(v.get("duration", 0.0) for v in videos)
    speech_dur = 0.0
    for v in videos:
        tr = transcripts.get(v["path"], {})
        for seg in tr.get("segments", []):
            speech_dur += max(0.0, seg["end"] - seg["start"])

    speech_ratio = (speech_dur / total_vid_dur) if total_vid_dur > 0 else 0.0

    # Multiple short clips or silent video + external audio/script => FACELESS
    if (len(videos) > 1 and speech_ratio < 0.25) or (not videos and images) or (audio and speech_ratio < 0.2):
        if scripts:
            txt = " ".join(s["content"].lower() for s in scripts)
            if any(k in txt for k in ("discipline", "mindset", "never give up", "focus", "success")):
                return "MOTIVATIONAL", preset_override or "MOTIVATIONAL"
        return "FACELESS", preset_override or "CINEMATIC"

    # Single video with widescreen movie dimensions or movie-like name
    if len(videos) == 1:
        v = videos[0]
        name_l = v["name"].lower()
        w, h = v.get("width", 0), v.get("height", 0)
        aspect = (w / h) if h > 0 else 1.0
        if any(k in name_l for k in ("movie", "film", "scene", "series", "episode", "cinema")):
            return "MOVIE_EDIT", preset_override or "MOVIE_EDIT"
        if speech_ratio >= 0.35 and len(v.get("scenes", [])) <= 6:
            return "TALKING_HEAD", preset_override or "TALKING_HEAD"
        if aspect >= 1.7 and v.get("has_audio"):
            return "MOVIE_EDIT", preset_override or "MOVIE_EDIT"

    if scripts and speech_ratio >= 0.2:
        return "STORYTELLING", preset_override or "STORYTELLING"

    return "CINEMATIC" if videos else "FACELESS", preset_override or "CINEMATIC"


def build_jobs_from_media(
    media_report: dict[str, Any],
    transcripts: dict[str, dict[str, Any]],
    preset_override: str | None = None,
) -> list[dict[str, Any]]:
    """Group inputs into independent jobs without merging unrelated standalone footage."""
    videos = media_report.get("videos", [])
    audio = media_report.get("audio", [])
    images = media_report.get("images", [])
    scripts = media_report.get("scripts", [])
    topics = media_report.get("topics", [])

    if not videos and not images and not audio:
        return []

    # Check if multiple videos should be separate jobs or combined B-roll
    if len(videos) > 1 and not audio and not scripts:
        # If multiple videos each have their own speech/audio, keep them separate jobs!
        speaking_videos = [
            v for v in videos if len(transcripts.get(v["path"], {}).get("segments", [])) >= 1
        ]
        if len(speaking_videos) == len(videos) or all(v.get("duration", 0) >= 15.0 for v in videos):
            jobs = []
            for idx, v in enumerate(videos, start=1):
                sub_report = {
                    "videos": [v],
                    "audio": [],
                    "images": [],
                    "scripts": [],
                    "topics": topics,
                }
                sub_tr = {v["path"]: transcripts.get(v["path"], {})}
                mode, preset = infer_content_mode(sub_report, sub_tr, preset_override)
                stem = Path(v["name"]).stem
                job_id = stem if stem.endswith("_reel") else f"{stem}_reel"
                jobs.append(
                    create_edit_plan(
                        job_id=job_id,
                        mode=mode,
                        preset_name=preset,
                        media_report=sub_report,
                        transcripts=sub_tr,
                    )
                )
            return jobs

    mode, preset = infer_content_mode(media_report, transcripts, preset_override)
    base_name = (
        Path(videos[0]["name"]).stem
        if videos
        else (Path(audio[0]["name"]).stem if audio else Path(images[0]["name"]).stem)
    )
    if len(videos) == 1:
        stem = Path(videos[0]["name"]).stem
        job_id = stem if stem.endswith("_reel") else f"{stem}_reel"
    else:
        job_id = "studio_reel"
    return [
        create_edit_plan(
            job_id=job_id,
            mode=mode,
            preset_name=preset,
            media_report=media_report,
            transcripts=transcripts,
        )
    ]


def _score_dialogue_window(segments: list[dict[str, Any]], start_idx: int, max_dur: float) -> tuple[int, float, float]:
    """Select contiguous dialogue segments preserving complete clauses."""
    if not segments:
        return 0, 0.0, 0.0
    s_time = max(0.0, segments[start_idx]["start"] - 0.15)
    end_idx = start_idx
    e_time = segments[start_idx]["end"] + 0.15
    for j in range(start_idx + 1, len(segments)):
        cand_end = segments[j]["end"] + 0.15
        if cand_end - s_time <= max_dur:
            end_idx = j
            e_time = cand_end
        else:
            break
    return end_idx, round(s_time, 3), round(e_time, 3)


def _trim_silence_spans(
    start: float,
    end: float,
    silences: list[dict[str, float]],
    min_keep_gap: float = 0.7,
) -> list[tuple[float, float]]:
    """Remove long internal dead air (> min_keep_gap) while keeping natural breathing pauses."""
    spans: list[tuple[float, float]] = []
    cursor = start
    for sil in silences:
        s0, s1 = sil["start"], sil["end"]
        if s1 <= start or s0 >= end:
            continue
        clipped_s0 = max(start, s0)
        clipped_s1 = min(end, s1)
        if clipped_s1 - clipped_s0 >= min_keep_gap:
            # Leave 0.15s natural pad before/after silence cut
            seg_end = min(end, clipped_s0 + 0.15)
            if seg_end - cursor >= 0.6:
                spans.append((round(cursor, 3), round(seg_end, 3)))
            cursor = max(cursor, clipped_s1 - 0.15)
    if end - cursor >= 0.6:
        spans.append((round(cursor, 3), round(end, 3)))
    return spans or [(round(start, 3), round(end, 3))]


def create_edit_plan(
    job_id: str,
    mode: str,
    preset_name: str,
    media_report: dict[str, Any],
    transcripts: dict[str, dict[str, Any]],
) -> dict[str, Any]:
    """Build a detailed, dialogue-safe edit plan JSON for a single Reel job."""
    settings = load_settings()
    out_cfg = settings.get("output", {})
    style = resolve_style_profile(preset_name)

    min_dur = float(out_cfg.get("default_min_duration", 20.0))
    max_dur = float(out_cfg.get("default_max_duration", 45.0))
    target_dur = float(style.get("target_duration_sec", 30.0))
    target_dur = max(min_dur, min(max_dur, target_dur))

    avg_shot = float(style.get("avg_shot_duration_sec", 3.0))
    min_shot = float(style.get("min_shot_duration_sec", 1.2))
    zoom_int = float(style.get("zoom_intensity", 0.06))
    punch_prob = float(style.get("punch_in_probability", 0.25))

    videos = media_report.get("videos", [])
    audio_files = media_report.get("audio", [])
    images = media_report.get("images", [])
    scripts = media_report.get("scripts", [])

    clips: list[dict[str, Any]] = []
    primary_audio_path: str | None = None
    hook_text = ""

    if len(videos) == 1 and mode in {"MOVIE_EDIT", "TALKING_HEAD", "CINEMATIC", "STORYTELLING", "MOTIVATIONAL"}:
        v = videos[0]
        v_dur = float(v["duration"])
        tr = transcripts.get(v["path"], {})
        segments = tr.get("segments", [])
        silences = v.get("audio_analysis", {}).get("silences", [])

        if segments:
            # Find strong opening hook sentence near start (or highest word density window)
            _, win_start, win_end = _score_dialogue_window(segments, 0, target_dur)
            # If video is shorter than target, use full available usable duration
            if v_dur <= max_dur:
                win_start = 0.0
                win_end = v_dur
            if mode == "TALKING_HEAD":
                raw_spans = _trim_silence_spans(win_start, win_end, silences, min_keep_gap=0.75)
            else:
                raw_spans = [(win_start, win_end)]

            # Subdivide long continuous spans into subtle punch-in / shot cadence blocks
            # without cutting audio abruptly (continuous audio, visual zoom variation)
            for idx_span, (sp_s, sp_e) in enumerate(raw_spans):
                span_len = sp_e - sp_s
                if span_len <= avg_shot * 1.4 or mode == "MOVIE_EDIT":
                    # Keep dialogue scenes intact; apply gentle motion
                    sub_chunks = [(sp_s, sp_e)]
                else:
                    # Split at nearest segment boundary when possible
                    sub_chunks = []
                    cur = sp_s
                    while sp_e - cur > avg_shot * 1.35:
                        ideal_split = cur + avg_shot
                        # Snap split to transcript segment boundary if within 1.0s
                        snapped = ideal_split
                        for seg in segments:
                            if abs(seg["end"] - ideal_split) <= 1.0 and seg["end"] - cur >= min_shot:
                                snapped = seg["end"]
                                break
                        sub_chunks.append((round(cur, 3), round(snapped, 3)))
                        cur = snapped
                    if sp_e - cur >= 0.5:
                        sub_chunks.append((round(cur, 3), round(sp_e, 3)))

                for c_idx, (cs, ce) in enumerate(sub_chunks):
                    use_punch = ((idx_span + c_idx) % 2 == 1) and (punch_prob >= 0.25)
                    clips.append(
                        {
                            "source_type": "video",
                            "path": v["path"],
                            "start": cs,
                            "end": ce,
                            "duration": round(ce - cs, 3),
                            "has_source_audio": v.get("has_audio", False),
                            "motion": "punch_in" if use_punch else ("push_in" if c_idx % 2 == 0 else "pull_out"),
                            "zoom_intensity": round(zoom_int * (1.35 if use_punch else 1.0), 3),
                            "is_hook": len(clips) == 0,
                        }
                    )

            hook_text = segments[0]["text"][:54] if segments else ""
        else:
            # No speech detected: select strongest scenes by visual motion/sharpness
            scenes = v.get("scenes") or [{"start": 0.0, "end": v_dur, "duration": v_dur}]
            acc_dur = 0.0
            for idx_sc, sc in enumerate(scenes):
                if acc_dur >= target_dur:
                    break
                take_dur = min(sc["duration"], avg_shot + 1.0, target_dur - acc_dur)
                if take_dur < 0.8 and v_dur > 2.0:
                    continue
                clips.append(
                    {
                        "source_type": "video",
                        "path": v["path"],
                        "start": sc["start"],
                        "end": round(sc["start"] + take_dur, 3),
                        "duration": round(take_dur, 3),
                        "has_source_audio": v.get("has_audio", False),
                        "motion": "push_in" if idx_sc % 2 == 0 else "pull_out",
                        "zoom_intensity": zoom_int,
                        "is_hook": len(clips) == 0,
                    }
                )
                acc_dur += take_dur

    else:
        # Multi-clip B-roll or image + audio assembly
        ext_audio = audio_files[0] if audio_files else None
        if ext_audio:
            primary_audio_path = ext_audio["path"]
            desired_total = min(max_dur, max(min_dur if ext_audio["duration"] >= min_dur else ext_audio["duration"], ext_audio["duration"]))
        else:
            desired_total = target_dur

        acc = 0.0
        pool_idx = 0
        visual_items = [{"type": "video", "item": v} for v in videos] + [
            {"type": "image", "item": im} for im in images
        ]
        while acc < desired_total - 0.3 and visual_items:
            entry = visual_items[pool_idx % len(visual_items)]
            pool_idx += 1
            remaining = desired_total - acc
            if entry["type"] == "video":
                v = entry["item"]
                v_dur = float(v["duration"])
                take = min(v_dur, avg_shot, remaining)
                if take < 0.6:
                    take = min(v_dur, remaining)
                clips.append(
                    {
                        "source_type": "video",
                        "path": v["path"],
                        "start": 0.0,
                        "end": round(take, 3),
                        "duration": round(take, 3),
                        "has_source_audio": v.get("has_audio", False) and not primary_audio_path,
                        "motion": "push_in" if len(clips) % 2 == 0 else "pull_out",
                        "zoom_intensity": zoom_int,
                        "is_hook": len(clips) == 0,
                    }
                )
                acc += take
            else:
                im = entry["item"]
                take = min(avg_shot, remaining)
                clips.append(
                    {
                        "source_type": "image",
                        "path": im["path"],
                        "start": 0.0,
                        "end": round(take, 3),
                        "duration": round(take, 3),
                        "has_source_audio": False,
                        "motion": "push_in" if len(clips) % 2 == 0 else "pull_out",
                        "zoom_intensity": zoom_int,
                        "is_hook": len(clips) == 0,
                    }
                )
                acc += take
            if pool_idx > 40:
                break

        if scripts and not hook_text:
            first_line = scripts[0]["content"].splitlines()[0].strip()
            hook_text = first_line[:54]

    total_duration = round(sum(c["duration"] for c in clips), 3)
    plan = {
        "job_id": job_id,
        "mode": mode,
        "preset": preset_name,
        "target_duration": total_duration,
        "primary_audio_path": primary_audio_path,
        "hook_text": hook_text,
        "clips": clips,
        "style": style,
    }

    plan_path = get_export_dir() / "Project_Files" / f"{job_id}_edit_plan.json"
    plan_path.parent.mkdir(parents=True, exist_ok=True)
    plan_path.write_text(json.dumps(plan, indent=2), encoding="utf-8")
    logger.info("Edit plan written: %s (mode=%s, preset=%s, clips=%d, dur=%.2fs)", plan_path.name, mode, preset_name, len(clips), total_duration)
    return plan
