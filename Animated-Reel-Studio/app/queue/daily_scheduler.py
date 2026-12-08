"""Daily topic selection, duration enforcement, and scheduled batch runner."""

from __future__ import annotations

import datetime as dt
import json
from pathlib import Path
from typing import Any

import yaml

from app.common import STUDIO_ROOT, get_logger, load_settings
from app.queue.drive_queue import (
    _load_registry,
    compute_job_fingerprint,
    discover_inbox_topic_files,
    ensure_animated_drive_structure,
    process_drive_queue,
    recover_interrupted_jobs,
    retry_failed_jobs,
    submit_job,
)

logger = get_logger("daily_scheduler")

DEFAULT_TOPIC_QUEUE_PATH = STUDIO_ROOT / "config" / "topic_queue.yaml"


def load_topic_queue(queue_path: Path | None = None) -> dict[str, Any]:
    """Load configurable topic queue YAML."""
    target = (queue_path or DEFAULT_TOPIC_QUEUE_PATH).resolve()
    if not target.exists():
        raise FileNotFoundError(f"Topic queue file not found: {target}")
    data = yaml.safe_load(target.read_text(encoding="utf-8")) or {}
    if not isinstance(data, dict) or not isinstance(data.get("topics", []), list):
        raise ValueError(f"Invalid topic queue YAML structure in {target}")
    return data


def enforce_production_duration(
    requested_sec: float | None,
    min_sec: float = 60.0,
    max_sec: float = 90.0,
    allow_short_smoke: bool = False,
) -> float:
    """Enforce vertical Reel duration within [60, 90] seconds unless short smoke mode is enabled."""
    val = float(requested_sec if requested_sec is not None else 70.0)
    if allow_short_smoke:
        return max(10.0, min(max_sec, val))
    return max(float(min_sec), min(float(max_sec), val))


def _known_fingerprints(drive_root: Path) -> set[str]:
    dirs = ensure_animated_drive_structure(drive_root)
    reg = _load_registry(drive_root)
    known = set(reg.get("fingerprints", {}).keys())
    for jf in dirs["jobs"].glob("*.json"):
        try:
            j = json.loads(jf.read_text(encoding="utf-8"))
            if j.get("fingerprint"):
                known.add(str(j["fingerprint"]))
        except Exception:
            continue
    return known


def _known_normalized_topics(drive_root: Path) -> set[str]:
    dirs = ensure_animated_drive_structure(drive_root)
    seen: set[str] = set()
    for jf in dirs["jobs"].glob("*.json"):
        try:
            j = json.loads(jf.read_text(encoding="utf-8"))
            t = str(j.get("topic", "")).strip().lower()
            if t:
                seen.add(t)
        except Exception:
            continue
    for af in dirs["archive"].glob("*_completed.json"):
        try:
            j = json.loads(af.read_text(encoding="utf-8"))
            t = str(j.get("topic", "")).strip().lower()
            if t:
                seen.add(t)
        except Exception:
            continue
    return seen


def select_next_topics(
    drive_root: Path,
    queue_path: Path | None = None,
    count: int = 2,
    allow_short_smoke: bool = False,
) -> list[dict[str, Any]]:
    """Select up to `count` distinct, non-duplicate topics from topic_queue.yaml."""
    if count <= 0:
        return []

    cfg = load_topic_queue(queue_path)
    defaults = cfg.get("defaults", {}) or {}
    settings_vid = load_settings().get("video", {})
    min_d = float(defaults.get("min_duration_sec", settings_vid.get("target_min_duration_sec", 60.0)))
    max_d = float(defaults.get("max_duration_sec", settings_vid.get("target_max_duration_sec", 90.0)))
    default_dur = float(defaults.get("target_duration_sec", 70.0))

    known_fps = _known_fingerprints(drive_root)
    known_topics = _known_normalized_topics(drive_root)
    selected: list[dict[str, Any]] = []
    batch_topics: set[str] = set()
    batch_fps: set[str] = set()

    enabled_entries = [t for t in cfg.get("topics", []) if isinstance(t, dict) and t.get("enabled", True)]
    ordered = sorted(enabled_entries, key=lambda x: int(x.get("priority", 0)), reverse=True)

    for item in ordered:
        raw_topic = str(item.get("topic", "")).strip()
        if not raw_topic:
            continue
        norm_topic = raw_topic.lower()
        if norm_topic in known_topics or norm_topic in batch_topics:
            continue

        dur = enforce_production_duration(
            item.get("target_duration_sec", default_dur),
            min_sec=min_d,
            max_sec=max_d,
            allow_short_smoke=allow_short_smoke,
        )
        fp = compute_job_fingerprint(
            {
                "topic": raw_topic,
                "custom_script": item.get("custom_script"),
                "category": item.get("category"),
                "style": item.get("style"),
                "voice": item.get("voice"),
                "music_mood": item.get("music_mood"),
                "target_duration_sec": dur,
            }
        )
        if fp in known_fps or fp in batch_fps:
            continue

        selected.append(
            {
                "topic": raw_topic,
                "custom_script": item.get("custom_script"),
                "category": item.get("category"),
                "style": item.get("style"),
                "voice": item.get("voice"),
                "music_mood": item.get("music_mood"),
                "target_duration_sec": dur,
                "priority": int(item.get("priority", 0)),
                "fingerprint": fp,
            }
        )
        batch_topics.add(norm_topic)
        batch_fps.add(fp)
        if len(selected) >= count:
            break

    return selected


def run_daily_production(
    drive_root: Path,
    work_root: Path,
    queue_path: Path | None = None,
    count: int = 2,
    prefer_ollama: bool = True,
    retry_failed: bool = False,
    allow_short_smoke: bool = False,
    dry_run: bool = False,
) -> dict[str, Any]:
    """Run one daily scheduled production cycle picking up to `count` distinct topics."""
    dirs = ensure_animated_drive_structure(drive_root)
    recovered = recover_interrupted_jobs(drive_root)
    requeued = retry_failed_jobs(drive_root) if retry_failed else []
    discovered = discover_inbox_topic_files(drive_root, wait_sec=0.0)

    pending_existing = 0
    for jf in sorted(dirs["jobs"].glob("*.json")):
        try:
            if json.loads(jf.read_text(encoding="utf-8")).get("status") == "pending":
                pending_existing += 1
        except Exception:
            continue

    needed = max(0, count - pending_existing)
    selected_topics = select_next_topics(
        drive_root=drive_root,
        queue_path=queue_path,
        count=needed,
        allow_short_smoke=allow_short_smoke,
    )

    enqueued_ids: list[str] = []
    if not dry_run:
        for entry in selected_topics:
            sub = submit_job(
                drive_root=drive_root,
                topic=entry["topic"],
                custom_script=entry.get("custom_script"),
                category=entry.get("category"),
                style=entry.get("style"),
                voice=entry.get("voice"),
                music_mood=entry.get("music_mood"),
                target_duration_sec=entry["target_duration_sec"],
            )
            if sub.get("created"):
                enqueued_ids.append(sub["job_id"])

    run_stamp = dt.datetime.now(dt.timezone.utc).strftime("%Y%m%d_%H%M%S")
    if dry_run:
        summary = {
            "ok": True,
            "dry_run": True,
            "run_timestamp": dt.datetime.now(dt.timezone.utc).isoformat(),
            "requested_count": count,
            "existing_pending_count": pending_existing,
            "selected_topics": selected_topics,
            "enqueued_job_ids": [],
            "recovered": recovered,
            "requeued_failed": requeued,
            "discovered": discovered,
            "processed_count": 0,
            "completed_count": 0,
            "failed_count": 0,
            "results": [],
        }
        report_file = dirs["out_reports"] / f"daily_run_{run_stamp}_dry_run.json"
        report_file.write_text(json.dumps(summary, indent=2), encoding="utf-8")
        summary["daily_report_path"] = str(report_file)
        return summary

    queue_summary = process_drive_queue(
        drive_root=drive_root,
        work_root=work_root,
        retry_failed=False,  # already retried above if requested
        prefer_ollama=prefer_ollama,
        wait_sec=0.0,
        max_jobs=count,
    )

    ok = queue_summary["failed_count"] == 0
    summary = {
        "ok": ok,
        "dry_run": False,
        "run_timestamp": dt.datetime.now(dt.timezone.utc).isoformat(),
        "requested_count": count,
        "existing_pending_count": pending_existing,
        "selected_topics": selected_topics,
        "enqueued_job_ids": enqueued_ids,
        "recovered": recovered,
        "requeued_failed": requeued,
        "discovered": discovered,
        "processed_count": queue_summary["processed_count"],
        "completed_count": queue_summary["completed_count"],
        "failed_count": queue_summary["failed_count"],
        "results": queue_summary["results"],
        "human_visual_review_required": True,
        "auto_publish": False,
    }
    report_file = dirs["out_reports"] / f"daily_run_{run_stamp}.json"
    report_file.write_text(json.dumps(summary, indent=2), encoding="utf-8")
    summary["daily_report_path"] = str(report_file)
    return summary
