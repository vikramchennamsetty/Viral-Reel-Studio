"""Phase 9 tests: isolated Drive queue, duplicate protection, state recovery, and notebook JSON."""

from __future__ import annotations

import json
import sys
from pathlib import Path

STUDIO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(STUDIO_ROOT))

from app.queue.drive_queue import (  # noqa: E402
    discover_inbox_topic_files,
    ensure_animated_drive_structure,
    recover_interrupted_jobs,
    retry_failed_jobs,
    submit_job,
)


def test_animated_colab_notebook_valid():
    nb_path = STUDIO_ROOT / "notebooks" / "AI_Animated_Reel_Studio_Colab.ipynb"
    assert nb_path.exists()
    nb = json.loads(nb_path.read_text(encoding="utf-8"))
    assert nb["nbformat"] == 4
    src = "\n".join("".join(c.get("source", [])) for c in nb["cells"])
    assert "AI-Animated-Reel-Studio-Cloud" in src
    assert "userdata.get" in src


def test_animated_drive_queue_duplicate_and_recovery(tmp_path):
    drive_root = tmp_path / "AI-Animated-Reel-Studio-Cloud"
    dirs = ensure_animated_drive_structure(drive_root)
    for expected in ("INBOX", "OUTPUT/Final", "OUTPUT/Projects", "OUTPUT/Reports", "ASSETS", "MUSIC", "SFX", "ARCHIVE"):
        assert (drive_root / expected).exists()

    # Duplicate submission protection
    r1 = submit_job(drive_root, topic="An explanation of quantum computing", style="CYBER_EXPLAINER")
    assert r1["created"] is True
    r2 = submit_job(drive_root, topic="An explanation of quantum computing", style="CYBER_EXPLAINER")
    assert r2["created"] is False and r2["duplicate"] is True

    # INBOX text file discovery
    (dirs["inbox"] / "my_topic.txt").write_text("Five facts about black holes\n", encoding="utf-8")
    discovered = discover_inbox_topic_files(drive_root, wait_sec=0.0)
    assert len(discovered) == 1

    # Interrupted mid-stage job recovery
    jf = dirs["jobs"] / f"{r1['job_id']}.json"
    jdata = json.loads(jf.read_text(encoding="utf-8"))
    jdata["status"] = "rendering"
    jf.write_text(json.dumps(jdata), encoding="utf-8")
    rec = recover_interrupted_jobs(drive_root)
    assert r1["job_id"] in rec
    assert json.loads(jf.read_text(encoding="utf-8"))["status"] == "pending"

    # Failed job retry
    jdata["status"] = "failed"
    jf.write_text(json.dumps(jdata), encoding="utf-8")
    retried = retry_failed_jobs(drive_root)
    assert r1["job_id"] in retried
    assert json.loads(jf.read_text(encoding="utf-8"))["status"] == "pending"
