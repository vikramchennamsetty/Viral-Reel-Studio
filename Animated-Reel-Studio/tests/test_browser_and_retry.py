"""Tests for Remotion browser detection, Snap-stub rejection, diagnostics, and failed-job retry."""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

STUDIO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(STUDIO_ROOT))

from app.common import (  # noqa: E402
    diagnose_browser,
    find_browser_executable,
    is_snap_stub,
)
from app.queue.drive_queue import (  # noqa: E402
    ensure_animated_drive_structure,
    retry_failed_jobs,
    submit_job,
)
from app.renderer.remotion_renderer import render_animated_reel  # noqa: E402


def test_snap_stub_detection_and_rejection(tmp_path, monkeypatch):
    fake_snap = tmp_path / "chromium-browser"
    fake_snap.write_text("#!/bin/sh\necho 'Command requires the chromium snap to be installed.'\nexit 1\n", encoding="utf-8")
    assert is_snap_stub(fake_snap) is True

    # Explicit ARS_BROWSER_EXECUTABLE pointing to Snap stub must be rejected
    monkeypatch.setenv("ARS_BROWSER_EXECUTABLE", str(fake_snap))
    assert find_browser_executable() is None

    diag = diagnose_browser(fake_snap, studio_root=STUDIO_ROOT)
    assert diag["exists"] is True
    assert diag["is_snap_stub"] is True
    assert diag["headless_launch_ok"] is False


def test_browser_detection_and_missing_browser_error(tmp_path, monkeypatch):
    # Real host Chrome/Edge should pass detection & headless diagnostics locally
    monkeypatch.delenv("ARS_BROWSER_EXECUTABLE", raising=False)
    detected = find_browser_executable(STUDIO_ROOT)
    assert detected is not None and Path(detected).exists()

    diag = diagnose_browser(detected, studio_root=STUDIO_ROOT)
    assert diag["exists"] is True
    assert diag["is_snap_stub"] is False
    assert diag["headless_launch_ok"] is True
    assert diag["remotion_version"] != "not_installed"

    # Explicit missing path fails fast inside renderer without running Node
    missing = tmp_path / "nonexistent_chrome"
    monkeypatch.setenv("ARS_BROWSER_EXECUTABLE", str(missing))
    assert find_browser_executable(STUDIO_ROOT) is None

    dummy_wav = tmp_path / "dummy.wav"
    dummy_wav.write_bytes(b"RIFF")
    res = render_animated_reel(
        project_id="missing_browser_test",
        storyboard={
            "topic": "Test",
            "category": "Technology and AI",
            "style": "CYBER_EXPLAINER",
            "hook": "Hook",
            "ending_cta": "CTA",
            "estimated_duration_sec": 5,
            "scenes": [],
        },
        subtitles_info={"cues": []},
        mixed_wav=dummy_wav,
    )
    assert res["ok"] is False
    assert "ARS_BROWSER_EXECUTABLE" in res["error"] or "browser" in res["error"].lower()


def test_explicit_remotion_browser_path_detection(tmp_path, monkeypatch):
    # Simulate Remotion's node_modules/.remotion/chrome-headless-shell discovery
    fake_studio = tmp_path / "studio"
    exe_name = "chrome-headless-shell.exe" if sys.platform.startswith("win") else "chrome-headless-shell"
    fake_bin = fake_studio / "node_modules" / ".remotion" / "chrome-headless-shell" / "win64" / exe_name
    fake_bin.parent.mkdir(parents=True, exist_ok=True)
    fake_bin.write_bytes(b"MZ_FAKE_EXECUTABLE" + b"\x00" * 20480)
    if not sys.platform.startswith("win"):
        os.chmod(fake_bin, 0o755)

    monkeypatch.delenv("ARS_BROWSER_EXECUTABLE", raising=False)
    found = find_browser_executable(studio_root=fake_studio)
    assert found == str(fake_bin)


def test_retry_failed_drive_job_without_duplicate(tmp_path):
    drive_root = tmp_path / "AI-Animated-Reel-Studio-Cloud"
    dirs = ensure_animated_drive_structure(drive_root)
    job_id = "How_artificial_intelligence_20261207_153520_b962b8"

    # Seed the failed job & registry entry exactly as produced by a failed Colab run
    sub = submit_job(drive_root, topic="How artificial intelligence works", style="CYBER_EXPLAINER")
    assert sub["created"] is True
    orig_file = Path(sub["job_file"])
    job_data = json.loads(orig_file.read_text(encoding="utf-8"))
    fp = job_data["fingerprint"]
    job_data["job_id"] = job_id
    job_data["status"] = "failed"
    job_data["error"] = "Command '/usr/bin/chromium-browser' requires the chromium snap to be installed."
    orig_file.unlink()

    failed_file = dirs["jobs"] / f"{job_id}.json"
    failed_file.write_text(json.dumps(job_data, indent=2), encoding="utf-8")
    reg_file = dirs["archive"] / "job_registry.json"
    reg_file.write_text(json.dumps({"fingerprints": {fp: {"job_id": job_id, "status": "failed"}}}), encoding="utf-8")

    # Submitting the same topic again must be blocked as duplicate
    dup = submit_job(drive_root, topic="How artificial intelligence works", style="CYBER_EXPLAINER")
    assert dup["created"] is False and dup["duplicate"] is True

    # Retrying failed job restores exact job_id to pending with error cleared
    requeued = retry_failed_jobs(drive_root, job_id=job_id)
    assert requeued == [job_id]
    updated = json.loads(failed_file.read_text(encoding="utf-8"))
    assert updated["status"] == "pending"
    assert updated["retry_count"] == 0
    assert updated["error"] is None
