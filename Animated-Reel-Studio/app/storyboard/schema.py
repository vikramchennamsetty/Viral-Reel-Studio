"""JSON Schema and Pydantic validator for Animated-Reel-Studio storyboards."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import jsonschema
from pydantic import BaseModel, Field

ALLOWED_CATEGORIES = [
    "Educational explainers",
    "Technology and AI",
    "Science and facts",
    "Business and finance education",
    "Fictional storytelling",
    "General knowledge",
    "Other mixed topics",
]

SCENE_TEMPLATES = [
    "hook_3d_hero",
    "kinetic_statement",
    "animated_diagram",
    "chart_stats",
    "orbital_planet_3d",
    "tech_object_3d",
    "data_pillars_3d",
    "infographic_steps",
    "story_atmosphere",
    "cta_outro",
]

SFX_CUES = ["none", "whoosh", "impact", "riser", "notification", "ambient_pulse"]

STORYBOARD_JSON_SCHEMA: dict[str, Any] = {
    "$schema": "https://json-schema.org/draft/2020-12/schema",
    "title": "AnimatedReelStoryboard",
    "type": "object",
    "required": [
        "project_id",
        "topic",
        "topic_summary",
        "target_audience",
        "category",
        "style",
        "provider_used",
        "hook",
        "narration_script",
        "word_count",
        "estimated_duration_sec",
        "music_mood",
        "ending_cta",
        "scenes",
    ],
    "properties": {
        "project_id": {"type": "string", "minLength": 1},
        "topic": {"type": "string", "minLength": 1},
        "topic_summary": {"type": "string", "minLength": 1},
        "target_audience": {"type": "string", "minLength": 1},
        "category": {"type": "string", "enum": ALLOWED_CATEGORIES},
        "style": {"type": "string", "minLength": 1},
        "provider_used": {"type": "string", "enum": ["ollama", "user_script", "deterministic_fallback"]},
        "hook": {"type": "string", "minLength": 1},
        "narration_script": {"type": "string", "minLength": 10},
        "word_count": {"type": "integer", "minimum": 10},
        "estimated_duration_sec": {"type": "number", "minimum": 5.0, "maximum": 120.0},
        "music_mood": {"type": "string", "minLength": 1},
        "ending_cta": {"type": "string", "minLength": 1},
        "scenes": {
            "type": "array",
            "minItems": 2,
            "items": {
                "type": "object",
                "required": [
                    "scene_id",
                    "template",
                    "start_sec",
                    "end_sec",
                    "duration_sec",
                    "narration_text",
                    "visual_description",
                    "animation_type",
                    "camera_movement",
                    "background",
                    "main_objects",
                    "object_movement",
                    "text_overlays",
                    "transition",
                    "music_cue",
                    "sfx_cue",
                ],
                "properties": {
                    "scene_id": {"type": "string", "minLength": 1},
                    "template": {"type": "string", "enum": SCENE_TEMPLATES},
                    "start_sec": {"type": "number", "minimum": 0.0},
                    "end_sec": {"type": "number", "exclusiveMinimum": 0.0},
                    "duration_sec": {"type": "number", "minimum": 1.0},
                    "narration_text": {"type": "string", "minLength": 1},
                    "visual_description": {"type": "string", "minLength": 1},
                    "animation_type": {"type": "string", "minLength": 1},
                    "camera_movement": {"type": "string", "minLength": 1},
                    "background": {"type": "string", "minLength": 1},
                    "main_objects": {"type": "array", "items": {"type": "string"}, "minItems": 1},
                    "object_movement": {"type": "string", "minLength": 1},
                    "text_overlays": {
                        "type": "object",
                        "required": ["heading", "highlight_keyword"],
                        "properties": {
                            "heading": {"type": "string"},
                            "highlight_keyword": {"type": "string"},
                            "stat_value": {"type": "string"},
                            "bullets": {"type": "array", "items": {"type": "string"}},
                        },
                    },
                    "transition": {"type": "string", "enum": ["cut", "crossfade", "wipe_up", "zoom_through"]},
                    "music_cue": {"type": "string"},
                    "sfx_cue": {"type": "string", "enum": SFX_CUES},
                    "visual_brief": {"type": "object"},
                    "visual_asset": {"type": "object"},
                },
            },
        },
        "reel_visual_identity": {"type": "object"},
    },
}


class TextOverlaySpec(BaseModel):
    heading: str = ""
    highlight_keyword: str = ""
    stat_value: str = ""
    bullets: list[str] = Field(default_factory=list)


class SceneSpec(BaseModel):
    scene_id: str
    template: str
    start_sec: float
    end_sec: float
    duration_sec: float
    narration_text: str
    visual_description: str
    animation_type: str
    camera_movement: str
    background: str
    main_objects: list[str]
    object_movement: str
    text_overlays: TextOverlaySpec
    transition: str = "crossfade"
    music_cue: str = "steady"
    sfx_cue: str = "none"
    visual_brief: dict[str, Any] | None = None
    visual_asset: dict[str, Any] | None = None


class StoryboardModel(BaseModel):
    project_id: str
    topic: str
    topic_summary: str
    target_audience: str
    category: str
    style: str
    provider_used: str
    hook: str
    narration_script: str
    word_count: int
    estimated_duration_sec: float
    music_mood: str
    ending_cta: str
    reel_visual_identity: dict[str, Any] | None = None
    scenes: list[SceneSpec]


def validate_storyboard(data: dict[str, Any]) -> StoryboardModel:
    """Validate storyboard dict against both JSON Schema and Pydantic timing invariants."""
    jsonschema.validate(instance=data, schema=STORYBOARD_JSON_SCHEMA)
    model = StoryboardModel.model_validate(data)

    # Verify monotonic contiguous scene timing
    prev_end = 0.0
    for idx, sc in enumerate(model.scenes):
        if sc.end_sec <= sc.start_sec:
            raise ValueError(f"Scene {sc.scene_id} has invalid span {sc.start_sec}..{sc.end_sec}")
        if abs((sc.end_sec - sc.start_sec) - sc.duration_sec) > 0.15:
            raise ValueError(f"Scene {sc.scene_id} duration mismatch")
        if idx > 0 and abs(sc.start_sec - prev_end) > 0.15:
            raise ValueError(f"Scene {sc.scene_id} start {sc.start_sec} is not contiguous with {prev_end}")
        prev_end = sc.end_sec

    return model


def save_storyboard(storyboard: dict[str, Any], path: Path) -> Path:
    validate_storyboard(storyboard)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(storyboard, indent=2), encoding="utf-8")
    return path
