"""Independent Google Drive queue manager for MyDrive/AI-Animated-Reel-Studio-Cloud/."""

from __future__ import annotations

import datetime as dt
import hashlib
import json
import os
import re
import shutil
import time
from pathlib import Path
from typing import Any

from app.common import STUDIO_ROOT, get_logger
from app.pipeline import run_animated_reel_project

logger = get_logger("animated_drive_queue")

VALID_JOB_STATES = (
    "pending",
    "planning",
    "storyboard_ready",
    "generating_audio",
    "generating_visuals",
    "rendering",
    "quality_check",
    "completed",
    "failed",
)

ACTIVE_IN_FLIGHT_STATES = {
    "planning",
    "storyboard_ready",
    "generating_audio",
    "generating_visuals",
    "rendering",
    "quality_check",
}

TEMP_UPLOAD_SUFFIXES = {".tmp", ".part", ".crdownload", ".uploading", ".partial"}


def _utc_now() -> str:
    return dt.datetime.now(dt.timezone.utc).isoformat()


def _atomic_write_json(target: Path, payload: dict[str, Any]) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_suffix(target.suffix + ".tmp")
    tmp.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    os.replace(tmp, target)


def _atomic_copy(src: Path, dest: Path) -> None:
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_name(f".{dest.name}.uploading")
    shutil.copy2(src, tmp)
    os.replace(tmp, dest)


def _unique_dest(folder: Path, filename: str) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    cand = folder / filename
    if not cand.exists():
        return cand
    stem = Path(filename).stem
    ext = Path(filename).suffix
    stamp = dt.datetime.now(dt.timezone.utc).strftime("%Y%m%d_%H%M%S")
    cand = folder / f"{stem}_{stamp}{ext}"
    idx = 2
    while cand.exists():
        cand = folder / f"{stem}_{stamp}_{idx}{ext}"
        idx += 1
    return cand


def ensure_animated_drive_structure(drive_root: Path) -> dict[str, Path]:
    """Create isolated Drive folders under MyDrive/AI-Animated-Reel-Studio-Cloud/."""
    dirs = {
        "root": drive_root,
        "inbox": drive_root / "INBOX",
        "jobs": drive_root / "INBOX" / "_jobs",
        "output": drive_root / "OUTPUT",
        "out_final": drive_root / "OUTPUT" / "Final",
        "out_projects": drive_root / "OUTPUT" / "Projects",
        "out_preview": drive_root / "OUTPUT" / "Preview",
        "out_reports": drive_root / "OUTPUT" / "Reports",
        "assets": drive_root / "ASSETS",
        "music": drive_root / "MUSIC",
        "sfx": drive_root / "SFX",
        "archive": drive_root / "ARCHIVE",
    }
    for p in dirs.values():
        p.mkdir(parents=True, exist_ok=True)
    return dirs


def compute_job_fingerprint(payload: dict[str, Any]) -> str:
    canonical = json.dumps(
        {
            "topic": str(payload.get("topic", "")).strip().lower(),
            "custom_script": str(payload.get("custom_script") or "").strip(),
            "category": payload.get("category"),
            "style": payload.get("style"),
            "voice": payload.get("voice"),
            "music_mood": payload.get("music_mood"),
            "target_duration_sec": float(payload.get("target_duration_sec", 70.0)),
        },
        sort_keys=True,
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()[:16]


def is_file_complete(path: Path, wait_sec: float = 1.0) -> bool:
    if not path.is_file() or path.name.startswith("."):
        return False
    if path.suffix.lower() in TEMP_UPLOAD_SUFFIXES:
        return False
    try:
        s1 = path.stat().st_size
        if s1 <= 0:
            return False
        if wait_sec > 0:
            time.sleep(wait_sec)
        return s1 == path.stat().st_size
    except OSError:
        return False


def _load_registry(drive_root: Path) -> dict[str, Any]:
    reg = drive_root / "ARCHIVE" / "job_registry.json"
    if not reg.exists():
        return {"fingerprints": {}}
    try:
        return json.loads(reg.read_text(encoding="utf-8"))
    except Exception:
        return {"fingerprints": {}}


def _save_registry(drive_root: Path, reg: dict[str, Any]) -> None:
    _atomic_write_json(drive_root / "ARCHIVE" / "job_registry.json", reg)


def submit_job(
    drive_root: Path,
    topic: str,
    custom_script: str | None = None,
    category: str | None = None,
    style: str | None = None,
    voice: str | None = None,
    music_mood: str | None = None,
    target_duration_sec: float = 70.0,
) -> dict[str, Any]:
    """Create a pending JSON job in Drive INBOX/_jobs/ with duplicate protection."""
    clean_topic = (topic or "").strip()
    if not clean_topic or not re.search(r"[A-Za-z0-9]", clean_topic):
        raise ValueError("Topic must be non-empty and contain alphanumeric characters.")

    dirs = ensure_animated_drive_structure(drive_root)
    reg = _load_registry(drive_root)
    fp = compute_job_fingerprint(
        {
            "topic": clean_topic,
            "custom_script": custom_script,
            "category": category,
            "style": style,
            "voice": voice,
            "music_mood": music_mood,
            "target_duration_sec": target_duration_sec,
        }
    )
    existing = reg.get("fingerprints", {}).get(fp)
    if existing and existing.get("status") in ({"pending", "completed", "failed"} | ACTIVE_IN_FLIGHT_STATES):
        return {"created": False, "duplicate": True, "existing": existing}

    slug = re.sub(r"[^A-Za-z0-9_-]+", "_", clean_topic)[:28].strip("_") or "animated_reel"
    stamp = dt.datetime.now(dt.timezone.utc).strftime("%Y%m%d_%H%M%S")
    job_id = f"{slug}_{stamp}_{fp[:6]}"
    job_data = {
        "job_id": job_id,
        "status": "pending",
        "fingerprint": fp,
        "created_at": _utc_now(),
        "updated_at": _utc_now(),
        "retry_count": 0,
        "max_retries": 2,
        "topic": clean_topic,
        "custom_script": custom_script,
        "category": category,
        "style": style,
        "voice": voice,
        "music_mood": music_mood,
        "target_duration_sec": float(target_duration_sec),
        "checkpoints": {},
        "outputs": {},
        "error": None,
    }
    job_file = dirs["jobs"] / f"{job_id}.json"
    _atomic_write_json(job_file, job_data)
    reg.setdefault("fingerprints", {})[fp] = {"job_id": job_id, "status": "pending"}
    _save_registry(drive_root, reg)
    return {"created": True, "duplicate": False, "job_id": job_id, "job_file": str(job_file)}


def discover_inbox_topic_files(drive_root: Path, wait_sec: float = 1.0) -> list[str]:
    """Convert .txt/.md/.json topic submissions in Drive INBOX/ into pending job manifests."""
    dirs = ensure_animated_drive_structure(drive_root)
    created_ids: list[str] = []
    for p in sorted(dirs["inbox"].iterdir()):
        if not is_file_complete(p, wait_sec=wait_sec):
            continue
        if p.suffix.lower() in {".txt", ".md"}:
            text = p.read_text(encoding="utf-8", errors="replace").strip()
            if not text:
                continue
            lines = text.splitlines()
            topic = lines[0].lstrip("# ").strip()
            if not topic or not re.search(r"[A-Za-z0-9]", topic):
                logger.warning("Skipping INBOX text file without valid topic heading: %s", p.name)
                continue
            script = "\n".join(lines[1:]).strip() or None
            res = submit_job(drive_root, topic=topic, custom_script=script)
            if res.get("created"):
                created_ids.append(res["job_id"])
                _atomic_copy(p, _unique_dest(dirs["archive"], p.name))
                p.unlink(missing_ok=True)
        elif p.suffix.lower() == ".json":
            try:
                data = json.loads(p.read_text(encoding="utf-8"))
                if data.get("topic"):
                    res = submit_job(
                        drive_root,
                        topic=data["topic"],
                        custom_script=data.get("custom_script"),
                        category=data.get("category"),
                        style=data.get("style"),
                        voice=data.get("voice"),
                        music_mood=data.get("music_mood"),
                        target_duration_sec=float(data.get("target_duration_sec", 70.0)),
                    )
                    if res.get("created"):
                        created_ids.append(res["job_id"])
                        _atomic_copy(p, _unique_dest(dirs["archive"], p.name))
                        p.unlink(missing_ok=True)
            except Exception as exc:
                logger.warning("Skipping invalid INBOX JSON %s: %s", p.name, exc)
    return created_ids


def recover_interrupted_jobs(drive_root: Path) -> list[str]:
    """Recover jobs interrupted in mid-flight states back to pending (or failed if retries exhausted)."""
    dirs = ensure_animated_drive_structure(drive_root)
    reg = _load_registry(drive_root)
    recovered: list[str] = []

    for jf in sorted(dirs["jobs"].glob("*.json")):
        try:
            job = json.loads(jf.read_text(encoding="utf-8"))
        except Exception:
            continue
        if job.get("status") not in ACTIVE_IN_FLIGHT_STATES:
            continue

        jid = job["job_id"]
        fp = job.get("fingerprint", "")
        retries = int(job.get("retry_count", 0)) + 1
        max_retries = int(job.get("max_retries", 2))
        job["retry_count"] = retries
        job["updated_at"] = _utc_now()

        if retries <= max_retries:
            job["status"] = "pending"
            job["recovery_note"] = f"Recovered from interrupted stage ({retries}/{max_retries})"
            _atomic_write_json(jf, job)
            if fp:
                reg.setdefault("fingerprints", {})[fp] = {"job_id": jid, "status": "pending"}
            recovered.append(jid)
        else:
            job["status"] = "failed"
            job["error"] = f"Exceeded max_retries ({max_retries}) after interruptions."
            _atomic_write_json(jf, job)
            if fp:
                reg.setdefault("fingerprints", {})[fp] = {"job_id": jid, "status": "failed"}

    _save_registry(drive_root, reg)
    return recovered


def retry_failed_jobs(drive_root: Path, job_id: str | None = None) -> list[str]:
    dirs = ensure_animated_drive_structure(drive_root)
    reg = _load_registry(drive_root)
    requeued: list[str] = []
    for jf in sorted(dirs["jobs"].glob("*.json")):
        try:
            job = json.loads(jf.read_text(encoding="utf-8"))
        except Exception:
            continue
        if job.get("status") != "failed":
            continue
        if job_id and job.get("job_id") != job_id:
            continue
        job["status"] = "pending"
        job["retry_count"] = 0
        job["error"] = None
        job["updated_at"] = _utc_now()
        _atomic_write_json(jf, job)
        fp = job.get("fingerprint", "")
        if fp:
            reg.setdefault("fingerprints", {})[fp] = {"job_id": job["job_id"], "status": "pending"}
        requeued.append(job["job_id"])
    _save_registry(drive_root, reg)
    return requeued


def process_drive_queue(
    drive_root: Path,
    work_root: Path,
    retry_failed: bool = False,
    prefer_ollama: bool = True,
    wait_sec: float = 0.5,
    max_jobs: int | None = None,
) -> dict[str, Any]:
    """Process pending Animated-Reel-Studio jobs sequentially using local work_root."""
    dirs = ensure_animated_drive_structure(drive_root)
    recovered = recover_interrupted_jobs(drive_root)
    requeued = retry_failed_jobs(drive_root) if retry_failed else []
    discovered = discover_inbox_topic_files(drive_root, wait_sec=wait_sec)
    reg = _load_registry(drive_root)

    pending_files = []
    for jf in sorted(dirs["jobs"].glob("*.json")):
        try:
            j = json.loads(jf.read_text(encoding="utf-8"))
            if j.get("status") == "pending":
                pending_files.append(jf)
        except Exception:
            continue

    if max_jobs is not None and max_jobs >= 0:
        pending_files = pending_files[:max_jobs]

    results = []
    for jf in pending_files:
        job = json.loads(jf.read_text(encoding="utf-8"))
        jid = job["job_id"]
        fp = job.get("fingerprint", "")
        local_out = work_root / jid / "output"

        def _update_stage(stage: str, extra: dict[str, Any]) -> None:
            job["status"] = stage
            job["updated_at"] = _utc_now()
            job["checkpoints"][stage] = _utc_now()
            if extra:
                job["checkpoints"].update(extra)
            _atomic_write_json(jf, job)
            if fp:
                reg.setdefault("fingerprints", {})[fp] = {"job_id": jid, "status": stage}
                _save_registry(drive_root, reg)

        try:
            res = run_animated_reel_project(
                topic=job["topic"],
                project_id=jid,
                custom_script=job.get("custom_script"),
                category=job.get("category"),
                style=job.get("style"),
                voice=job.get("voice"),
                music_mood=job.get("music_mood"),
                target_duration_sec=float(job.get("target_duration_sec", 70.0)),
                output_root=local_out,
                prefer_ollama=prefer_ollama,
                on_stage=_update_stage,
            )

            # Upload final MP4, Project files (including visuals/), Preview QC frames, and QC reports to Drive OUTPUT/
            mp4_src = Path(res["manifest"]["output_mp4"])
            mp4_dest = _unique_dest(dirs["out_final"], mp4_src.name)
            _atomic_copy(mp4_src, mp4_dest)

            proj_src_dir = local_out / "Projects" / jid
            proj_dest_dir = dirs["out_projects"] / jid
            for pf in sorted(proj_src_dir.rglob("*")):
                if pf.is_file():
                    rel_pf = pf.relative_to(proj_src_dir)
                    target_pf = proj_dest_dir / rel_pf
                    _atomic_copy(pf, _unique_dest(target_pf.parent, target_pf.name))

            preview_src_dir = local_out / "Preview" / f"{jid}_qc_frames"
            preview_dest_dir = dirs["out_preview"] / f"{jid}_qc_frames"
            if preview_src_dir.exists():
                for qf in sorted(preview_src_dir.glob("*")):
                    if qf.is_file():
                        _atomic_copy(qf, _unique_dest(preview_dest_dir, qf.name))

            for rf in sorted((local_out / "Reports").glob("*")):
                if rf.is_file():
                    _atomic_copy(rf, _unique_dest(dirs["out_reports"], rf.name))

            job["status"] = "completed" if res["ok"] else "failed"
            job["updated_at"] = _utc_now()
            job["outputs"] = {
                "final_mp4": str(mp4_dest),
                "projects_dir": str(proj_dest_dir),
                "preview_dir": str(preview_dest_dir),
                "reports_dir": str(dirs["out_reports"]),
                "qc_status": res["manifest"]["qc_status"],
            }
            if not res["ok"]:
                job["error"] = "Automated technical QC failed"
            _atomic_write_json(jf, job)
            if fp:
                reg.setdefault("fingerprints", {})[fp] = {"job_id": jid, "status": job["status"], "output": str(mp4_dest)}
                _save_registry(drive_root, reg)

            # Archive completed job JSON copy
            _atomic_copy(jf, _unique_dest(dirs["archive"], f"{jid}_{job['status']}.json"))
            results.append({"job_id": jid, "ok": res["ok"], "status": job["status"], "output": str(mp4_dest)})
        except Exception as exc:
            err = str(exc)
            logger.error("Animated Drive job %s failed: %s", jid, err)
            job["status"] = "failed"
            job["updated_at"] = _utc_now()
            job["error"] = err
            _atomic_write_json(jf, job)
            err_report = dirs["out_reports"] / f"{jid}_error.txt"
            err_report.write_text(f"Job ID: {jid}\nError: {err}\n", encoding="utf-8")
            if fp:
                reg.setdefault("fingerprints", {})[fp] = {"job_id": jid, "status": "failed", "error": err}
                _save_registry(drive_root, reg)
            results.append({"job_id": jid, "ok": False, "status": "failed", "error": err})
        finally:
            shutil.rmtree(work_root / jid, ignore_errors=True)

    return {
        "drive_root": str(drive_root),
        "recovered": recovered,
        "requeued_failed": requeued,
        "discovered": discovered,
        "processed_count": len(results),
        "completed_count": sum(1 for r in results if r["ok"]),
        "failed_count": sum(1 for r in results if not r["ok"]),
        "results": results,
    }
