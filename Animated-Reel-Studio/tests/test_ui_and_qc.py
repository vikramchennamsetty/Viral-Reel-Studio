"""Tests for lightweight FastAPI web UI and QC report structure."""

from __future__ import annotations

import json
import sys
from pathlib import Path

from fastapi.testclient import TestClient

STUDIO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(STUDIO_ROOT))

from app.ui.server import app  # noqa: E402


def test_web_ui_endpoints_load():
    client = TestClient(app)
    resp = client.get("/")
    assert resp.status_code == 200
    assert "AI Animated Reel Studio" in resp.text
    assert "Create New Reel" in resp.text

    bad = client.post("/api/jobs", json={"topic": "   "})
    assert bad.status_code == 400


def test_smoke_qc_report_separates_technical_from_visual_review():
    rep_path = STUDIO_ROOT / "output" / "Reports" / "smoke_15s_test_qc_report.json"
    if not rep_path.exists():
        return
    rep = json.loads(rep_path.read_text(encoding="utf-8"))
    assert rep["automated_technical_status"] == "PASS"
    assert rep["human_visual_review_status"] == "PENDING_HUMAN_VISUAL_REVIEW"
    assert rep["publish_ready"] is False
    assert rep["resolution"] == "1080x1920"
    assert rep["video_codec"] == "h264"
    assert rep["audio_codec"] == "aac"
