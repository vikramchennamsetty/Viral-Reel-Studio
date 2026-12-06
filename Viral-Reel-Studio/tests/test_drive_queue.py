"""Tests for portable cloud helpers, Colab notebook validity, and Drive JSON job queue."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import yaml

SCRIPTS_DIR = Path(__file__).resolve().parent.parent / "scripts"
sys.path.insert(0, str(SCRIPTS_DIR))

from common import (  # noqa: E402
    STUDIO_ROOT,
    get_ffmpeg_bin,
    get_ffprobe_bin,
    resolve_caption_font_name,
    resolve_font_path,
    run_cmd,
)
from drive_queue import (  # noqa: E402
    discover_inbox_jobs,
    ensure_drive_structure,
    is_upload_complete,
    list_pending_jobs,
    process_one_drive_job,
    recover_interrupted_jobs,
    retry_failed_jobs,
    run_drive_queue,
)


def test_portable_ffmpeg_and_font_resolution():
    assert Path(get_ffmpeg_bin()).exists()
    assert Path(get_ffprobe_bin()).exists()
    font = resolve_font_path("C:/NonExistent/FakeFont.ttf")
    # Either resolves a real OS font or returns None gracefully (never crashes)
    assert font is None or font.exists()
    assert isinstance(resolve_caption_font_name("Segoe UI"), str)


def test_colab_notebook_valid_nbformat():
    nb_path = STUDIO_ROOT.parent / "notebooks" / "AI_Reel_Studio_Colab.ipynb"
    assert nb_path.exists()
    nb = json.loads(nb_path.read_text(encoding="utf-8"))
    assert nb["nbformat"] == 4
    assert len(nb["cells"]) >= 4
    joined = "\n".join("".join(c.get("source", [])) for c in nb["cells"])
    assert "drive_queue.py" in joined
    assert "google.colab" in joined


def test_drive_queue_discovery_duplicate_and_incomplete_protection(tmp_path):
    drive_root = tmp_path / "DriveStudio"
    dirs = ensure_drive_structure(drive_root)

    # Incomplete upload (.part and 0-byte file) must be ignored
    part_file = dirs["inbox"] / "uploading.mp4.part"
    part_file.write_bytes(b"12345")
    empty_file = dirs["inbox"] / "empty.mp4"
    empty_file.write_bytes(b"")
    assert is_upload_complete(part_file, stability_wait_sec=0) is False
    assert is_upload_complete(empty_file, stability_wait_sec=0) is False

    # Valid video file in INBOX
    valid_clip = dirs["inbox"] / "clip_alpha.mp4"
    proc = run_cmd(
        [
            get_ffmpeg_bin(), "-y", "-hide_banner", "-loglevel", "error",
            "-f", "lavfi", "-i", "testsrc2=size=640x360:rate=30:duration=6",
            "-f", "lavfi", "-i", "sine=frequency=440:duration=6",
            "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p",
            "-c:a", "aac", "-shortest", str(valid_clip),
        ],
        timeout=60,
    )
    assert proc.returncode == 0, proc.stderr

    created = discover_inbox_jobs(drive_root, default_preset="CINEMATIC", stability_wait_sec=0.1)
    assert len(created) == 1
    assert len(list_pending_jobs(drive_root)) == 1

    # Duplicate discovery must NOT create a second job
    created_again = discover_inbox_jobs(drive_root, default_preset="CINEMATIC", stability_wait_sec=0.1)
    assert len(created_again) == 0


def test_drive_queue_interrupted_recovery(tmp_path):
    drive_root = tmp_path / "DriveRecovery"
    dirs = ensure_drive_structure(drive_root)

    stuck_job = {
        "job_id": "stuck_job_001",
        "status": "processing",
        "retry_count": 0,
        "max_retries": 1,
        "source_files": ["demo.mp4"],
        "source_fingerprints": ["deadbeef12345678"],
    }
    stuck_path = dirs["jobs_processing"] / "stuck_job_001.json"
    stuck_path.write_text(json.dumps(stuck_job), encoding="utf-8")

    recovered = recover_interrupted_jobs(drive_root)
    assert recovered == ["stuck_job_001"]
    assert not stuck_path.exists()
    pending_path = dirs["jobs_pending"] / "stuck_job_001.json"
    assert pending_path.exists()
    assert json.loads(pending_path.read_text(encoding="utf-8"))["retry_count"] == 1

    # Simulate second interruption exceeding max_retries=1 -> moves to failed
    pending_path.replace(stuck_path)
    recovered2 = recover_interrupted_jobs(drive_root)
    assert recovered2 == []
    assert (dirs["jobs_failed"] / "stuck_job_001.json").exists()


def test_drive_queue_end_to_end_synthetic_job(tmp_path):
    drive_root = tmp_path / "DriveE2E"
    work_root = tmp_path / "ColabWork"
    local_cache = STUDIO_ROOT / ".cache"
    cache_dir = local_cache if (local_cache / "huggingface").exists() else (tmp_path / "ColabCache")
    dirs = ensure_drive_structure(drive_root)

    clip = dirs["inbox"] / "cloud_test_clip.mp4"
    proc = run_cmd(
        [
            get_ffmpeg_bin(), "-y", "-hide_banner", "-loglevel", "error",
            "-f", "lavfi", "-i", "testsrc2=size=1280x720:rate=30:duration=8",
            "-f", "lavfi", "-i", "sine=frequency=330:duration=8",
            "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p",
            "-c:a", "aac", "-shortest", str(clip),
        ],
        timeout=60,
    )
    assert proc.returncode == 0, proc.stderr

    summary = run_drive_queue(
        drive_root=drive_root,
        work_root=work_root,
        cache_dir=cache_dir,
        default_preset="CINEMATIC",
        stability_wait_sec=0.1,
        cleanup_local=True,
    )
    assert summary["newly_enqueued_count"] == 1
    assert summary["completed_count"] == 1
    assert summary["failed_count"] == 0

    out_mp4s = list(dirs["out_final"].glob("*.mp4"))
    out_reports = list(dirs["out_reports"].glob("*_quality_report.json"))
    completed_jobs = list(dirs["jobs_completed"].glob("*.json"))
    assert len(out_mp4s) == 1
    assert len(out_reports) == 1
    assert len(completed_jobs) == 1

    # Re-running queue must NOT re-render the already-completed file
    summary2 = run_drive_queue(
        drive_root=drive_root,
        work_root=work_root,
        cache_dir=cache_dir,
        default_preset="CINEMATIC",
        stability_wait_sec=0.1,
    )
    assert summary2["newly_enqueued_count"] == 0
    assert summary2["processed_count"] == 0


def test_ci_yaml_valid_and_failed_job_retry_and_logs(tmp_path):
    ci_path = STUDIO_ROOT.parent / ".github" / "workflows" / "ci-linux.yml"
    assert ci_path.exists()
    ci_cfg = yaml.safe_load(ci_path.read_text(encoding="utf-8"))
    assert "jobs" in ci_cfg and "linux-pipeline-test" in ci_cfg["jobs"]

    drive_root = tmp_path / "DriveFailRetry"
    work_root = tmp_path / "Work"
    cache_dir = tmp_path / "Cache"
    dirs = ensure_drive_structure(drive_root)

    # Create a corrupt video file to trigger a real failure and test error log upload + retry
    bad_clip = dirs["inbox"] / "corrupt_clip.mp4"
    bad_clip.write_bytes(b"NOT_A_VALID_MP4_HEADER_BYTES")
    created = discover_inbox_jobs(drive_root, stability_wait_sec=0.0)
    assert len(created) == 1

    res = process_one_drive_job(drive_root, created[0], work_root, cache_dir)
    assert res["ok"] is False
    assert res["status"] == "failed"
    assert len(list(dirs["jobs_failed"].glob("*.json"))) == 1
    assert len(list(dirs["out_logs"].glob("*_error.txt"))) == 1

    # Duplicate discovery must NOT create a second job while failed job exists
    assert len(discover_inbox_jobs(drive_root, stability_wait_sec=0.0)) == 0

    # Safe explicit retry moves failed job back to pending
    requeued = retry_failed_jobs(drive_root)
    assert len(requeued) == 1
    assert len(list(dirs["jobs_failed"].glob("*.json"))) == 0
    assert len(list_pending_jobs(drive_root)) == 1

    # Verify already-uploaded interrupted checkpoint promotes directly to completed without re-rendering
    fake_out = dirs["out_final"] / "already_uploaded.mp4"
    fake_out.write_bytes(b"mp4data")
    proc_ckpt = {
        "job_id": "ckpt_done_001",
        "status": "processing",
        "retry_count": 0,
        "max_retries": 2,
        "source_fingerprints": ["1122334455667788"],
        "checkpoints": {"uploaded_to_drive": True},
        "outputs": {"videos": [str(fake_out)]},
    }
    (dirs["jobs_processing"] / "ckpt_done_001.json").write_text(json.dumps(proc_ckpt), encoding="utf-8")
    recover_interrupted_jobs(drive_root)
    assert (dirs["jobs_completed"] / "ckpt_done_001.json").exists()
    assert not (dirs["jobs_pending"] / "ckpt_done_001.json").exists()
