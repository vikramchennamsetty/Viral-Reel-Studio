"""Tests for scene-aware visuals, caption matching, fallback visuals, daily scheduler, Drive sync, and workflow."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import yaml
from PIL import Image

STUDIO_ROOT = Path(__file__).resolve().parent.parent
REPO_ROOT = STUDIO_ROOT.parent
sys.path.insert(0, str(STUDIO_ROOT))

from app.audio.subtitles import generate_synced_subtitles  # noqa: E402
from app.planner.planner import generate_plan_and_storyboard  # noqa: E402
from app.quality_control.qc import run_quality_control  # noqa: E402
from app.queue.daily_scheduler import (  # noqa: E402
    enforce_production_duration,
    run_daily_production,
    select_next_topics,
)
from app.queue.drive_queue import ensure_animated_drive_structure, submit_job  # noqa: E402
from app.queue.drive_sync import GoogleDriveSync, check_drive_auth_from_env  # noqa: E402
from app.visuals.scene_visuals import _find_matching_cc0_asset, generate_scene_visuals  # noqa: E402


def test_scene_to_caption_matching_unique_prompts_and_consistency(tmp_path):
    sb = generate_plan_and_storyboard(
        topic="How AI agents plan, verify, and execute tools safely",
        project_id="vis_sync_01",
        target_duration_sec=70.0,
        prefer_ollama=False,
    )
    proj_dir = tmp_path / "proj"
    subs = generate_synced_subtitles(sb, voice_wav=None, out_dir=proj_dir, project_id="vis_sync_01", use_whisper_fallback=False)
    vis = generate_scene_visuals(sb, subs, out_dir=proj_dir, project_id="vis_sync_01")

    assert vis["ok"] is True
    n_scenes = len(sb["scenes"])
    assert vis["unique_prompt_count"] == n_scenes
    assert vis["unique_background_count"] == n_scenes
    assert vis["fallback_count"] == 0
    assert Path(vis["manifest_path"]).exists()

    # Visual identity stays cohesive across every scene of the same reel
    theme_id = sb["reel_visual_identity"]["theme_id"]
    for sc, rec in zip(sb["scenes"], vis["scenes"]):
        assert sc["visual_brief"]["theme_id"] == theme_id
        assert Path(rec["asset_path"]).exists()
        assert rec["license"].startswith("CC0-1.0")
        assert rec["source"] == "procedural_scene_synthesizer"
        assert len(rec["matched_captions"]) >= 1
        for cue in rec["matched_captions"]:
            assert cue["end"] > sc["start_sec"]
            assert cue["start"] < sc["end_sec"]


def test_no_silent_unrelated_cc0_substitution_and_explicit_fallback(tmp_path):
    # Create an unrelated CC0 catalog entry (e.g. ocean whale) and verify tech scene does NOT silently match it
    fake_img = tmp_path / "ocean_whale.png"
    Image.new("RGB", (128, 128), color=(10, 40, 80)).save(fake_img)
    catalog_path = tmp_path / "catalog.json"
    catalog_path.write_text(
        json.dumps(
            {
                "assets": [
                    {
                        "path": str(fake_img),
                        "motif": "marine_biology",
                        "tags": ["whale", "ocean", "coral"],
                        "source": "curated_cc0",
                        "license": "CC0-1.0",
                    }
                ]
            }
        ),
        encoding="utf-8",
    )
    unrelated_brief = {
        "scene_id": "scene_01",
        "motif": "code_loop",
        "caption_keywords": ["software", "compiler", "tests"],
    }
    assert _find_matching_cc0_asset(unrelated_brief, catalog_path=catalog_path) is None

    # Test forced generation failure triggers explicit safe fallback rather than crashing or faking success
    sb = generate_plan_and_storyboard(
        topic="Why deterministic guardrails protect AI pipelines",
        project_id="vis_fb_01",
        target_duration_sec=15.0,
        prefer_ollama=False,
    )
    proj_dir = tmp_path / "proj_fb"
    subs = generate_synced_subtitles(sb, voice_wav=None, out_dir=proj_dir, project_id="vis_fb_01", use_whisper_fallback=False)
    vis = generate_scene_visuals(sb, subs, out_dir=proj_dir, project_id="vis_fb_01", simulate_failure_scenes={"scene_02"})

    assert vis["fallback_count"] == 1
    sc2 = [r for r in vis["scenes"] if r["scene_id"] == "scene_02"][0]
    assert sc2["fallback_used"] is True
    assert "Simulated primary visual generation error" in sc2["fallback_reason"]
    assert sc2["source"] == "safe_style_fallback_generator"
    assert Path(sc2["asset_path"]).exists()


def test_duration_enforcement_and_duplicate_topic_prevention(tmp_path):
    assert enforce_production_duration(12.0) == 60.0
    assert enforce_production_duration(75.0) == 75.0
    assert enforce_production_duration(140.0) == 90.0
    assert enforce_production_duration(15.0, allow_short_smoke=True) == 15.0

    drive_root = tmp_path / "drive"
    ensure_animated_drive_structure(drive_root)
    submit_job(drive_root, topic="Already Done Topic", category="Technology and AI", style="CYBER_EXPLAINER", target_duration_sec=70.0)

    qfile = tmp_path / "queue.yaml"
    qfile.write_text(
        yaml.safe_dump(
            {
                "defaults": {"target_duration_sec": 70.0, "min_duration_sec": 60.0, "max_duration_sec": 90.0},
                "topics": [
                    {"topic": "Already Done Topic", "category": "Technology and AI", "style": "CYBER_EXPLAINER", "priority": 100},
                    {"topic": "Fresh Topic Alpha", "category": "Science and facts", "style": "COSMIC_SCIENCE", "target_duration_sec": 20.0, "priority": 90},
                    {"topic": "fresh topic alpha", "category": "Science and facts", "style": "COSMIC_SCIENCE", "priority": 85},
                    {"topic": "Fresh Topic Beta", "category": "Business and finance education", "style": "FINANCE_CLEAN", "target_duration_sec": 120.0, "priority": 80},
                    {"topic": "Disabled Topic", "enabled": False, "priority": 99},
                ],
            }
        ),
        encoding="utf-8",
    )

    picked = select_next_topics(drive_root, queue_path=qfile, count=2)
    assert [p["topic"] for p in picked] == ["Fresh Topic Alpha", "Fresh Topic Beta"]
    assert picked[0]["target_duration_sec"] == 60.0  # clamped up to min 60s
    assert picked[1]["target_duration_sec"] == 90.0  # clamped down to max 90s


def test_daily_production_saves_drive_outputs_and_reports_failures(tmp_path, monkeypatch):
    drive_root = tmp_path / "AI-Animated-Reel-Studio-Cloud"
    work_root = tmp_path / "work"
    qfile = tmp_path / "daily_queue.yaml"
    qfile.write_text(
        yaml.safe_dump(
            {
                "defaults": {"target_duration_sec": 70.0, "min_duration_sec": 60.0, "max_duration_sec": 90.0},
                "topics": [
                    {"topic": "Topic One AI Loops", "priority": 100},
                    {"topic": "Topic Two Black Holes", "priority": 90},
                    {"topic": "Topic Three Unit Math", "priority": 80},
                ],
            }
        ),
        encoding="utf-8",
    )

    # Dry run selects 2 distinct topics cleanly without rendering
    dry = run_daily_production(drive_root, work_root, queue_path=qfile, count=2, dry_run=True)
    assert dry["ok"] is True
    assert len(dry["selected_topics"]) == 2
    assert dry["processed_count"] == 0

    def _fake_pipeline(**kwargs):
        pid = kwargs["project_id"]
        out_root = Path(kwargs["output_root"])
        final_mp4 = out_root / "Final" / f"{pid}.mp4"
        proj_dir = out_root / "Projects" / pid
        vis_dir = proj_dir / "visuals"
        prev_dir = out_root / "Preview" / f"{pid}_qc_frames"
        rep_dir = out_root / "Reports"
        for d in (final_mp4.parent, vis_dir, prev_dir, rep_dir):
            d.mkdir(parents=True, exist_ok=True)
        final_mp4.write_bytes(b"\x00\x00\x00\x18ftypmp42" + b"\x00" * 16000)
        (vis_dir / "scene_01_backdrop.png").write_bytes(b"PNG_DATA")
        (proj_dir / f"{pid}_visual_manifest.json").write_text("{}", encoding="utf-8")
        (prev_dir / "qc_frame_1.jpg").write_bytes(b"JPG_DATA")
        (rep_dir / f"{pid}_qc_report.json").write_text(json.dumps({"publish_ready": False}), encoding="utf-8")

        if "Topic_Two" in pid:
            return {
                "ok": False,
                "manifest": {"output_mp4": str(final_mp4), "qc_status": "FAIL"},
            }
        return {
            "ok": True,
            "manifest": {"output_mp4": str(final_mp4), "qc_status": "PASS"},
        }

    monkeypatch.setattr("app.queue.drive_queue.run_animated_reel_project", _fake_pipeline)
    summary = run_daily_production(drive_root, work_root, queue_path=qfile, count=2, dry_run=False)

    assert summary["processed_count"] == 2
    assert summary["completed_count"] == 1
    assert summary["failed_count"] == 1
    assert summary["ok"] is False  # Never silently report success when a job fails
    assert summary["auto_publish"] is False
    assert summary["human_visual_review_required"] is True
    assert Path(summary["daily_report_path"]).exists()
    assert len(list((drive_root / "OUTPUT" / "Final").glob("*.mp4"))) == 2
    assert len(list((drive_root / "OUTPUT" / "Preview").rglob("*.jpg"))) == 2
    assert len(list((drive_root / "OUTPUT" / "Projects").rglob("scene_01_backdrop.png"))) == 2


def test_drive_auth_checks_and_scheduled_workflow_safety_gates():
    missing = check_drive_auth_from_env({})
    assert missing["configured"] is False
    assert "GDRIVE_ROOT_FOLDER_ID" in missing["missing"]

    oauth_ok = check_drive_auth_from_env(
        {
            "GDRIVE_ROOT_FOLDER_ID": "folder_123",
            "GDRIVE_OAUTH_CLIENT_ID": "cid",
            "GDRIVE_OAUTH_CLIENT_SECRET": "csec",
            "GDRIVE_OAUTH_REFRESH_TOKEN": "rtok",
        }
    )
    assert oauth_ok["configured"] is True
    assert oauth_ok["auth_mode"] == "oauth2_refresh_token"

    sa_bad = check_drive_auth_from_env({"GDRIVE_ROOT_FOLDER_ID": "folder_123", "GDRIVE_SERVICE_ACCOUNT_JSON": "{not-json"})
    assert sa_bad["configured"] is False

    # Validate scheduled workflow YAML structure and confirm cron stays disabled until secrets & E2E pass
    wf_path = REPO_ROOT / ".github" / "workflows" / "daily-animated-reels.yml"
    raw_wf = wf_path.read_text(encoding="utf-8")
    parsed = yaml.safe_load(raw_wf)
    # PyYAML parses top-level `on:` key cleanly (or True in YAML 1.1)
    triggers = parsed.get("on") if "on" in parsed else parsed.get(True)
    assert "workflow_dispatch" in triggers
    assert "schedule" not in triggers  # Must stay disabled until Drive auth & E2E verification pass
    assert 'cron: "30 12 * * *"' in raw_wf  # 18:00 IST (12:30 UTC) ready when uncommented
    assert parsed["concurrency"]["group"] == "animated-reel-daily-production"
    assert parsed["concurrency"]["cancel-in-progress"] is False

    ci_wf = yaml.safe_load((REPO_ROOT / ".github" / "workflows" / "ci-animated-studio.yml").read_text(encoding="utf-8"))
    assert "jobs" in ci_wf and "animated-studio-ci" in ci_wf["jobs"]
    assert GoogleDriveSync is not None


def test_qc_flags_missing_visual_asset_and_preserves_human_gate(tmp_path):
    mp4 = tmp_path / "dummy.mp4"
    mp4.write_bytes(b"small")
    qc_fail = run_quality_control(
        project_id="qc_vis_test",
        mp4_path=mp4,
        storyboard={"scenes": []},
        subtitles_info={"cues": []},
        mixer_info={"ok": False},
    )
    assert qc_fail["automated_technical_status"] == "FAIL"
    assert qc_fail["publish_ready"] is False
