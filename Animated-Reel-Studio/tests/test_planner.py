"""Phase 3 tests: planner, non-equal scene timing, custom scripts, and storyboard JSON schema."""

from __future__ import annotations

import sys
from pathlib import Path

STUDIO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(STUDIO_ROOT))

from app.planner.planner import (  # noqa: E402
    align_storyboard_to_audio_duration,
    estimate_narration_duration,
    generate_plan_and_storyboard,
)
from app.storyboard.schema import validate_storyboard  # noqa: E402


def test_duration_estimation_scales_with_word_count():
    short_d = estimate_narration_duration("AI agents are fast.")
    long_d = estimate_narration_duration(
        "AI agents plan steps, execute tools, inspect logs, verify tests, and iterate automatically across software repositories."
    )
    assert long_d > short_d


def test_topic_planner_60_90_seconds_non_uniform_scenes():
    sb = generate_plan_and_storyboard(
        topic="Why AI agents will change software development",
        target_duration_sec=70.0,
        prefer_ollama=False,
    )
    model = validate_storyboard(sb)
    assert model.provider_used == "deterministic_fallback"
    assert 8 <= len(model.scenes) <= 12
    assert 55.0 <= model.estimated_duration_sec <= 90.0
    durations = {round(sc.duration_sec, 2) for sc in model.scenes}
    # Scene timings derive from narration length, not equal intervals
    assert len(durations) > 2
    templates = {sc.template for sc in model.scenes}
    assert len(templates) >= 4


def test_custom_script_planner_and_audio_alignment():
    custom = (
        "Black holes warp spacetime beyond recognition. "
        "Crossing the event horizon means even light cannot escape. "
        "Near the boundary, time slows down dramatically compared to deep space. "
        "Save this science breakdown and follow for more."
    )
    sb = generate_plan_and_storyboard(
        topic="Black holes",
        custom_script=custom,
        target_duration_sec=16.0,
        prefer_ollama=False,
    )
    assert sb["provider_used"] == "user_script"
    aligned = align_storyboard_to_audio_duration(sb, actual_audio_duration=14.4)
    assert abs(aligned["estimated_duration_sec"] - 15.0) < 0.2
    validate_storyboard(aligned)
