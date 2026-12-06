"""Google Drive JSON job queue manager for cloud-first Colab execution."""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import (  # noqa: E402
    AUDIO_EXTS,
    IMAGE_EXTS,
    STUDIO_ROOT,
    TEXT_EXTS,
    VIDEO_EXTS,
    get_logger,
)

logger = get_logger("drive_queue")

TEMP_UPLOAD_SUFFIXES = {".tmp", ".part", ".crdownload", ".uploading", ".partial"}
JOB_STATUSES = ("pending", "processing", "completed", "failed")


def _utc_now() -> str:
    return dt.datetime.now(dt.timezone.utc).isoformat()


def _sanitize_stem(name: str) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9_-]+", "_", Path(name).stem).strip("_")
    return cleaned[:40] or "reel_job"


def compute_file_fingerprint(path: Path, chunk_bytes: int = 512 * 1024) -> str:
    """Fast fingerprint combining file size + first/last chunk SHA-256."""
    size = path.stat().st_size
    h = hashlib.sha256()
    h.update(str(size).encode("utf-8"))
    with path.open("rb") as fh:
        h.update(fh.read(chunk_bytes))
        if size > chunk_bytes:
            fh.seek(max(0, size - chunk_bytes))
            h.update(fh.read(chunk_bytes))
    return h.hexdigest()[:16]


def is_upload_complete(path: Path, stability_wait_sec: float = 1.5) -> bool:
    """Verify a file is non-empty, not a partial upload suffix, and size-stable."""
    if not path.is_file() or path.name.startswith("."):
        return False
    if path.suffix.lower() in TEMP_UPLOAD_SUFFIXES:
        return False
    try:
        size1 = path.stat().st_size
        if size1 <= 0:
            return False
        if stability_wait_sec > 0:
            time.sleep(stability_wait_sec)
        size2 = path.stat().st_size
        return size1 == size2
    except OSError:
        return False


def ensure_drive_structure(drive_root: Path) -> dict[str, Path]:
    """Create standard Google Drive cloud studio folders if missing."""
    paths = {
        "root": drive_root,
        "inbox": drive_root / "INBOX",
        "jobs_pending": drive_root / "JOBS" / "pending",
        "jobs_processing": drive_root / "JOBS" / "processing",
        "jobs_completed": drive_root / "JOBS" / "completed",
        "jobs_failed": drive_root / "JOBS" / "failed",
        "out_final": drive_root / "OUTPUT" / "Final",
        "out_captions": drive_root / "OUTPUT" / "Captions",
        "out_reports": drive_root / "OUTPUT" / "Reports",
        "out_logs": drive_root / "OUTPUT" / "Logs",
        "style_ref": drive_root / "STYLE_REFERENCE",
        "assets": drive_root / "ASSETS",
    }
    for p in paths.values():
        p.mkdir(parents=True, exist_ok=True)
    return paths


def _atomic_write_json(target: Path, payload: dict[str, Any]) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = target.with_suffix(target.suffix + ".tmp")
    tmp_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    os.replace(tmp_path, target)


def _read_json(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def _load_registry(drive_root: Path) -> dict[str, Any]:
    reg_path = drive_root / "JOBS" / "registry.json"
    if not reg_path.exists():
        return {"fingerprints": {}}
    try:
        data = _read_json(reg_path)
        return data if isinstance(data, dict) else {"fingerprints": {}}
    except Exception:
        return {"fingerprints": {}}


def _save_registry(drive_root: Path, registry: dict[str, Any]) -> None:
    _atomic_write_json(drive_root / "JOBS" / "registry.json", registry)


def _unique_dest_file(folder: Path, filename: str) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    candidate = folder / filename
    if not candidate.exists():
        return candidate
    stem = Path(filename).stem
    ext = Path(filename).suffix
    stamp = dt.datetime.now(dt.timezone.utc).strftime("%Y%m%d_%H%M%S")
    candidate = folder / f"{stem}_{stamp}{ext}"
    idx = 2
    while candidate.exists():
        candidate = folder / f"{stem}_{stamp}_{idx}{ext}"
        idx += 1
    return candidate


def discover_inbox_jobs(
    drive_root: Path,
    default_preset: str | None = None,
    enable_tts: bool = False,
    stability_wait_sec: float = 1.5,
) -> list[Path]:
    """Scan Drive INBOX/ for new stable media files and enqueue unique pending job JSONs."""
    dirs = ensure_drive_structure(drive_root)
    inbox = dirs["inbox"]
    registry = _load_registry(drive_root)
    known_fps: dict[str, Any] = registry.setdefault("fingerprints", {})

    # Also inspect existing active/completed job files for duplicate protection
    for status in ("pending", "processing", "completed"):
        for jf in sorted((drive_root / "JOBS" / status).glob("*.json")):
            try:
                jd = _read_json(jf)
                for fp in jd.get("source_fingerprints", []):
                    known_fps.setdefault(fp, {"job_id": jd.get("job_id"), "status": status})
            except Exception:
                continue

    media_exts = VIDEO_EXTS | AUDIO_EXTS | IMAGE_EXTS
    candidates = [
        p
        for p in sorted(inbox.rglob("*"))
        if p.is_file() and p.suffix.lower() in media_exts and not p.name.startswith(".")
    ]

    created_jobs: list[Path] = []
    for src_path in candidates:
        if not is_upload_complete(src_path, stability_wait_sec=stability_wait_sec):
            logger.info("Skipping incomplete or unstable upload: %s", src_path.name)
            continue

        fp = compute_file_fingerprint(src_path)
        if fp in known_fps:
            existing_status = known_fps[fp].get("status", "known")
            if existing_status in {"pending", "processing", "completed", "failed"}:
                continue

        stamp = dt.datetime.now(dt.timezone.utc).strftime("%Y%m%d_%H%M%S")
        job_id = f"{_sanitize_stem(src_path.name)}_{stamp}_{fp[:6]}"

        # Attach optional matching sidecar script (<stem>.txt/.md in INBOX) if present
        sidecar_scripts = [
            str(sp.relative_to(inbox).as_posix())
            for sp in sorted(inbox.rglob("*"))
            if sp.is_file() and sp.suffix.lower() in TEXT_EXTS and sp.stem == src_path.stem
        ]

        job_payload = {
            "job_id": job_id,
            "status": "pending",
            "created_at": _utc_now(),
            "updated_at": _utc_now(),
            "preset": default_preset,
            "enable_tts": enable_tts,
            "retry_count": 0,
            "max_retries": 2,
            "source_files": [str(src_path.relative_to(inbox).as_posix())],
            "script_files": sidecar_scripts,
            "source_fingerprints": [fp],
            "checkpoints": {
                "discovered": True,
                "downloaded_to_local": False,
                "rendered_locally": False,
                "uploaded_to_drive": False,
            },
            "outputs": {},
            "error": None,
        }

        job_file = dirs["jobs_pending"] / f"{job_id}.json"
        _atomic_write_json(job_file, job_payload)
        known_fps[fp] = {"job_id": job_id, "status": "pending", "file": src_path.name}
        created_jobs.append(job_file)
        logger.info("Enqueued Drive job: %s (source=%s)", job_id, src_path.name)

    _save_registry(drive_root, registry)
    return created_jobs


def recover_interrupted_jobs(drive_root: Path) -> list[str]:
    """Move jobs left in JOBS/processing back to pending (or failed if retries exhausted)."""
    dirs = ensure_drive_structure(drive_root)
    registry = _load_registry(drive_root)
    recovered: list[str] = []

    for jf in sorted(dirs["jobs_processing"].glob("*.json")):
        try:
            job = _read_json(jf)
        except Exception:
            continue

        job_id = job.get("job_id", jf.stem)
        # If interruption occurred after Drive upload finished, finalize cleanly instead of re-rendering
        uploaded_videos = job.get("outputs", {}).get("videos", [])
        if job.get("checkpoints", {}).get("uploaded_to_drive") and uploaded_videos and all(Path(v).exists() for v in uploaded_videos):
            job["status"] = "completed"
            job["updated_at"] = _utc_now()
            job["last_recovery_note"] = "Finalized from uploaded checkpoint after session interruption."
            done_dest = dirs["jobs_completed"] / jf.name
            _atomic_write_json(done_dest, job)
            jf.unlink(missing_ok=True)
            for fp in job.get("source_fingerprints", []):
                registry.setdefault("fingerprints", {})[fp] = {"job_id": job_id, "status": "completed", "outputs": uploaded_videos}
            logger.info("Finalized already-uploaded interrupted job -> completed: %s", job_id)
            continue

        retries = int(job.get("retry_count", 0)) + 1
        max_retries = int(job.get("max_retries", 2))
        job["retry_count"] = retries
        job["updated_at"] = _utc_now()

        if retries <= max_retries:
            job["status"] = "pending"
            job["last_recovery_note"] = f"Recovered from interrupted session (attempt {retries}/{max_retries})."
            dest = dirs["jobs_pending"] / jf.name
            _atomic_write_json(dest, job)
            jf.unlink(missing_ok=True)
            for fp in job.get("source_fingerprints", []):
                registry.setdefault("fingerprints", {})[fp] = {"job_id": job_id, "status": "pending"}
            recovered.append(job_id)
            logger.warning("Recovered interrupted job -> pending: %s (retry %d)", job_id, retries)
        else:
            job["status"] = "failed"
            job["error"] = f"Exceeded max_retries ({max_retries}) after session interruptions."
            dest = dirs["jobs_failed"] / jf.name
            _atomic_write_json(dest, job)
            jf.unlink(missing_ok=True)
            for fp in job.get("source_fingerprints", []):
                registry.setdefault("fingerprints", {})[fp] = {"job_id": job_id, "status": "failed"}
            logger.error("Marked interrupted job failed (max retries reached): %s", job_id)

    _save_registry(drive_root, registry)
    return recovered


def retry_failed_jobs(drive_root: Path, job_id: str | None = None) -> list[str]:
    """Safely re-queue failed jobs (or a specific job_id) back to JOBS/pending."""
    dirs = ensure_drive_structure(drive_root)
    registry = _load_registry(drive_root)
    requeued: list[str] = []

    for jf in sorted(dirs["jobs_failed"].glob("*.json")):
        try:
            job = _read_json(jf)
        except Exception:
            continue
        jid = job.get("job_id", jf.stem)
        if job_id and jid != job_id:
            continue
        job["status"] = "pending"
        job["retry_count"] = 0
        job["error"] = None
        job["updated_at"] = _utc_now()
        job["last_retry_requested_at"] = _utc_now()
        dest = dirs["jobs_pending"] / jf.name
        _atomic_write_json(dest, job)
        jf.unlink(missing_ok=True)
        for fp in job.get("source_fingerprints", []):
            registry.setdefault("fingerprints", {})[fp] = {"job_id": jid, "status": "pending"}
        requeued.append(jid)
        logger.info("Re-queued failed job -> pending: %s", jid)

    _save_registry(drive_root, registry)
    return requeued


def list_pending_jobs(drive_root: Path) -> list[Path]:
    dirs = ensure_drive_structure(drive_root)
    return sorted(dirs["jobs_pending"].glob("*.json"))


def _stage_inputs_to_local(drive_root: Path, job: dict[str, Any], local_job_dir: Path) -> Path:
    """Copy source files & optional Drive style/assets from Drive to fast local disk."""
    inbox = drive_root / "INBOX"
    raw_dir = local_job_dir / "Raw_Footage"
    for sub in ("Videos", "Audio", "Images", "Scripts", "Topics"):
        (raw_dir / sub).mkdir(parents=True, exist_ok=True)

    for rel in job.get("source_files", []):
        src = inbox / rel
        if not src.exists():
            raise FileNotFoundError(f"Source file missing in Drive INBOX: {src}")
        ext = src.suffix.lower()
        if ext in VIDEO_EXTS:
            sub = "Videos"
        elif ext in AUDIO_EXTS:
            sub = "Audio"
        elif ext in IMAGE_EXTS:
            sub = "Images"
        else:
            sub = "Scripts"
        shutil.copy2(src, raw_dir / sub / src.name)

    for rel_s in job.get("script_files", []):
        s_src = inbox / rel_s
        if s_src.exists():
            shutil.copy2(s_src, raw_dir / "Scripts" / s_src.name)

    # Optional Drive STYLE.md and Style_Reference
    drive_style_dir = drive_root / "STYLE_REFERENCE"
    local_style_dir = local_job_dir / "Style_Reference"
    local_style_dir.mkdir(parents=True, exist_ok=True)
    if (drive_style_dir / "STYLE.md").exists():
        shutil.copy2(drive_style_dir / "STYLE.md", local_job_dir / "STYLE.md")

    # Optional Drive Assets (Music, Fonts)
    for asset_sub, exts in (("Music", AUDIO_EXTS), ("Fonts", {".ttf", ".otf"})):
        drive_sub = drive_root / "ASSETS" / asset_sub
        if drive_sub.exists():
            local_sub = local_job_dir / "Assets" / asset_sub
            local_sub.mkdir(parents=True, exist_ok=True)
            for af in drive_sub.iterdir():
                if af.is_file() and af.suffix.lower() in exts:
                    shutil.copy2(af, local_sub / af.name)

    return local_job_dir


def _atomic_copy_to_drive(src: Path, dest: Path) -> None:
    """Copy file to a staging name first and atomically rename on Drive."""
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp_dest = dest.with_name(f".{dest.name}.uploading")
    shutil.copy2(src, tmp_dest)
    os.replace(tmp_dest, dest)


def _upload_job_outputs(dirs: dict[str, Path], local_job_dir: Path, job_id: str) -> dict[str, Any]:
    """Copy local rendered MP4, captions, QC reports, and logs to Drive OUTPUT/ safely."""
    export_dir = local_job_dir / "Export"
    uploaded: dict[str, Any] = {"videos": [], "captions": [], "reports": [], "logs": []}

    for mp4 in sorted((export_dir / "Final").glob("*.mp4")):
        dest = _unique_dest_file(dirs["out_final"], mp4.name)
        _atomic_copy_to_drive(mp4, dest)
        uploaded["videos"].append(str(dest))

    for cap in sorted((export_dir / "Captions").glob("*")):
        if cap.is_file() and cap.suffix.lower() in {".ass", ".srt"}:
            dest = _unique_dest_file(dirs["out_captions"], cap.name)
            _atomic_copy_to_drive(cap, dest)
            uploaded["captions"].append(str(dest))

    for rep in sorted((export_dir / "Project_Files").glob("*_quality_report.*")):
        dest = _unique_dest_file(dirs["out_reports"], rep.name)
        _atomic_copy_to_drive(rep, dest)
        uploaded["reports"].append(str(dest))

    summary = export_dir / "Project_Files" / "latest_production_summary.json"
    if summary.exists():
        dest = _unique_dest_file(dirs["out_reports"], f"{job_id}_summary.json")
        _atomic_copy_to_drive(summary, dest)
        uploaded["reports"].append(str(dest))

    log_file = local_job_dir / "logs" / "studio.log"
    if log_file.exists():
        dest = _unique_dest_file(dirs["out_logs"], f"{job_id}.log")
        _atomic_copy_to_drive(log_file, dest)
        uploaded["logs"].append(str(dest))

    return uploaded


def process_one_drive_job(
    drive_root: Path,
    job_file: Path,
    work_root: Path,
    cache_dir: Path,
    python_exec: str | None = None,
    cleanup_local: bool = True,
) -> dict[str, Any]:
    """Claim one pending job, run run_pipeline.py on local work_root, upload to Drive, update status."""
    dirs = ensure_drive_structure(drive_root)
    registry = _load_registry(drive_root)
    job = _read_json(job_file)
    job_id = job["job_id"]

    # Claim -> processing
    proc_file = dirs["jobs_processing"] / job_file.name
    job["status"] = "processing"
    job["started_at"] = _utc_now()
    job["updated_at"] = _utc_now()
    _atomic_write_json(proc_file, job)
    job_file.unlink(missing_ok=True)
    for fp in job.get("source_fingerprints", []):
        registry.setdefault("fingerprints", {})[fp] = {"job_id": job_id, "status": "processing"}
    _save_registry(drive_root, registry)

    local_job_dir = work_root / job_id
    try:
        local_job_dir.mkdir(parents=True, exist_ok=True)
        _stage_inputs_to_local(drive_root, job, local_job_dir)
        job["checkpoints"]["downloaded_to_local"] = True
        job["updated_at"] = _utc_now()
        _atomic_write_json(proc_file, job)

        py_bin = python_exec or sys.executable
        cmd = [
            py_bin,
            str(STUDIO_ROOT / "scripts" / "run_pipeline.py"),
            "--data-dir", str(local_job_dir),
            "--raw-dir", str(local_job_dir / "Raw_Footage"),
            "--export-dir", str(local_job_dir / "Export"),
            "--temp-dir", str(local_job_dir / ".tmp"),
            "--cache-dir", str(cache_dir),
            "--job-id", job_id,
            "--force",
            "--skip-style-scan",
        ]
        if job.get("preset"):
            cmd.extend(["--preset", str(job["preset"])])
        if job.get("enable_tts"):
            cmd.append("--tts")

        env = os.environ.copy()
        env["VRS_STUDIO_ROOT"] = str(STUDIO_ROOT)
        env["VRS_DATA_DIR"] = str(local_job_dir)
        env["VRS_CACHE_DIR"] = str(cache_dir)
        env["VRS_TEMP_DIR"] = str(local_job_dir / ".tmp")
        env["VRS_LOGS_DIR"] = str(local_job_dir / "logs")
        if (local_job_dir / "Assets").exists():
            env["VRS_ASSETS_DIR"] = str(local_job_dir / "Assets")

        logger.info("Executing pipeline for Drive job %s on local disk %s", job_id, local_job_dir)
        proc = subprocess.run(cmd, env=env, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=1800)
        if proc.returncode != 0:
            raise RuntimeError(f"Pipeline exited with code {proc.returncode}: {proc.stderr[-1200:] or proc.stdout[-1200:]}")

        job["checkpoints"]["rendered_locally"] = True
        job["updated_at"] = _utc_now()
        _atomic_write_json(proc_file, job)

        uploaded = _upload_job_outputs(dirs, local_job_dir, job_id)
        if not uploaded["videos"]:
            raise RuntimeError("Pipeline completed without producing a final MP4 output.")

        job["checkpoints"]["uploaded_to_drive"] = True
        job["status"] = "completed"
        job["completed_at"] = _utc_now()
        job["updated_at"] = _utc_now()
        job["outputs"] = uploaded

        done_file = dirs["jobs_completed"] / proc_file.name
        _atomic_write_json(done_file, job)
        proc_file.unlink(missing_ok=True)
        for fp in job.get("source_fingerprints", []):
            registry.setdefault("fingerprints", {})[fp] = {"job_id": job_id, "status": "completed", "outputs": uploaded["videos"]}
        _save_registry(drive_root, registry)
        logger.info("Completed Drive job %s -> %s", job_id, uploaded["videos"][0])
        return {"ok": True, "job_id": job_id, "status": "completed", "outputs": uploaded}

    except Exception as exc:
        err_msg = str(exc)
        logger.error("Drive job %s failed: %s", job_id, err_msg)
        # Upload local studio.log and error log to Drive OUTPUT/Logs even when job fails
        uploaded_logs: list[str] = []
        local_log = local_job_dir / "logs" / "studio.log"
        if local_log.exists():
            log_dest = _unique_dest_file(dirs["out_logs"], f"{job_id}_failed.log")
            _atomic_copy_to_drive(local_log, log_dest)
            uploaded_logs.append(str(log_dest))
        err_dest = _unique_dest_file(dirs["out_logs"], f"{job_id}_error.txt")
        err_dest.write_text(f"Job ID: {job_id}\nFailed At: {_utc_now()}\nError:\n{err_msg}\n", encoding="utf-8")
        uploaded_logs.append(str(err_dest))

        job["status"] = "failed"
        job["failed_at"] = _utc_now()
        job["updated_at"] = _utc_now()
        job["error"] = err_msg
        job["outputs"] = {"logs": uploaded_logs}
        fail_file = dirs["jobs_failed"] / proc_file.name
        _atomic_write_json(fail_file, job)
        proc_file.unlink(missing_ok=True)
        for fp in job.get("source_fingerprints", []):
            registry.setdefault("fingerprints", {})[fp] = {"job_id": job_id, "status": "failed", "error": err_msg}
        _save_registry(drive_root, registry)
        return {"ok": False, "job_id": job_id, "status": "failed", "error": err_msg, "logs": uploaded_logs}

    finally:
        if cleanup_local and local_job_dir.exists():
            shutil.rmtree(local_job_dir, ignore_errors=True)


def run_drive_queue(
    drive_root: Path,
    work_root: Path,
    cache_dir: Path | None = None,
    default_preset: str | None = None,
    enable_tts: bool = False,
    recover_interrupted: bool = True,
    retry_failed: bool = False,
    stability_wait_sec: float = 1.5,
    cleanup_local: bool = True,
) -> dict[str, Any]:
    """Sequential cloud runner: recover interrupted -> optional retry failed -> discover INBOX -> process pending."""
    ensure_drive_structure(drive_root)
    recovered = recover_interrupted_jobs(drive_root) if recover_interrupted else []
    requeued_failed = retry_failed_jobs(drive_root) if retry_failed else []
    enqueued = discover_inbox_jobs(
        drive_root,
        default_preset=default_preset,
        enable_tts=enable_tts,
        stability_wait_sec=stability_wait_sec,
    )
    pending = list_pending_jobs(drive_root)
    resolved_cache = (cache_dir or (work_root / "_cache")).resolve()
    resolved_cache.mkdir(parents=True, exist_ok=True)

    results = []
    for jf in pending:
        res = process_one_drive_job(
            drive_root=drive_root,
            job_file=jf,
            work_root=work_root,
            cache_dir=resolved_cache,
            cleanup_local=cleanup_local,
        )
        results.append(res)

    summary = {
        "drive_root": str(drive_root),
        "recovered_jobs": recovered,
        "requeued_failed_jobs": requeued_failed,
        "newly_enqueued_count": len(enqueued),
        "processed_count": len(results),
        "completed_count": sum(1 for r in results if r.get("ok")),
        "failed_count": sum(1 for r in results if not r.get("ok")),
        "results": results,
    }
    return summary


def main() -> int:
    parser = argparse.ArgumentParser(description="Google Drive Job Queue Runner for Viral-Reel-Studio")
    parser.add_argument("--drive-root", type=str, required=True, help="Path to mounted Google Drive studio folder")
    parser.add_argument("--work-dir", type=str, default="/content/vrs_work", help="Fast local temporary workspace")
    parser.add_argument("--cache-dir", type=str, default=None, help="Shared model cache directory")
    parser.add_argument("--preset", type=str, default=None, help="Default preset for newly discovered INBOX files")
    parser.add_argument("--tts", action="store_true", help="Enable TTS for newly discovered script-only jobs")
    parser.add_argument("--discover-only", action="store_true", help="Only scan INBOX and print pending jobs")
    parser.add_argument("--no-recover", action="store_true", help="Skip recovering interrupted processing jobs")
    parser.add_argument("--retry-failed", action="store_true", help="Re-queue failed jobs back to pending")
    parser.add_argument("--stability-wait", type=float, default=1.5, help="Seconds to verify upload size stability")
    args = parser.parse_args()

    drive_root = Path(args.drive_root).resolve()
    work_root = Path(args.work_dir).resolve()
    work_root.mkdir(parents=True, exist_ok=True)

    if args.discover_only:
        ensure_drive_structure(drive_root)
        recovered = [] if args.no_recover else recover_interrupted_jobs(drive_root)
        requeued = retry_failed_jobs(drive_root) if args.retry_failed else []
        enqueued = discover_inbox_jobs(
            drive_root,
            default_preset=args.preset,
            enable_tts=args.tts,
            stability_wait_sec=args.stability_wait,
        )
        pending = [p.name for p in list_pending_jobs(drive_root)]
        print(json.dumps({"recovered": recovered, "requeued_failed": requeued, "enqueued": [p.name for p in enqueued], "pending": pending}, indent=2))
        return 0

    summary = run_drive_queue(
        drive_root=drive_root,
        work_root=work_root,
        cache_dir=Path(args.cache_dir).resolve() if args.cache_dir else None,
        default_preset=args.preset,
        enable_tts=args.tts,
        recover_interrupted=not args.no_recover,
        retry_failed=args.retry_failed,
        stability_wait_sec=args.stability_wait,
    )
    print(json.dumps(summary, indent=2))
    return 0 if summary["failed_count"] == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
