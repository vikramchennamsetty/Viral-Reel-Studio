"""Modular content planner: Ollama local LLM -> user script -> deterministic fallback."""

from __future__ import annotations

import datetime as dt
import json
import re
import urllib.error
import urllib.request
from typing import Any

from app.common import get_logger, load_settings
from app.storyboard.schema import ALLOWED_CATEGORIES, SCENE_TEMPLATES, validate_storyboard

logger = get_logger("planner")


def estimate_narration_duration(text: str, wpm: int = 150) -> float:
    """Estimate natural narration duration in seconds from word count and punctuation pauses."""
    words = [w for w in re.split(r"\s+", text.strip()) if w]
    if not words:
        return 2.0
    base_sec = (len(words) / max(90, wpm)) * 60.0
    sentence_pauses = len(re.findall(r"[.!?]", text)) * 0.28
    comma_pauses = text.count(",") * 0.12
    return round(max(1.8, base_sec + sentence_pauses + comma_pauses), 2)


def infer_category_and_style(topic: str, requested_category: str | None = None, requested_style: str | None = None) -> tuple[str, str, str]:
    """Infer category, visual style, and music mood from topic text."""
    t = topic.lower()
    if requested_category and requested_category in ALLOWED_CATEGORIES:
        cat = requested_category
    elif any(k in t for k in ("ai", "agent", "software", "quantum", "code", "robot", "algorithm", "computer")):
        cat = "Technology and AI"
    elif any(k in t for k in ("black hole", "space", "universe", "physics", "biology", "brain", "fact", "planet", "science")):
        cat = "Science and facts"
    elif any(k in t for k in ("startup", "money", "business", "finance", "invest", "market", "revenue")):
        cat = "Business and finance education"
    elif any(k in t for k in ("story", "mystery", "night", "detective", "secret", "once upon", "fiction")):
        cat = "Fictional storytelling"
    elif any(k in t for k in ("how ", "why ", "explain", "guide")):
        cat = "Educational explainers"
    else:
        cat = "General knowledge"

    style_map = {
        "Technology and AI": ("CYBER_EXPLAINER", "futuristic_electronic"),
        "Science and facts": ("COSMIC_SCIENCE", "ambient_cinematic"),
        "Business and finance education": ("FINANCE_CLEAN", "upbeat_minimal"),
        "Fictional storytelling": ("MYSTERY_NOIR", "dark_suspense"),
        "Educational explainers": ("CYBER_EXPLAINER", "curious_pulse"),
        "General knowledge": ("COSMIC_SCIENCE", "upbeat_ambient"),
        "Other mixed topics": ("CYBER_EXPLAINER", "curious_pulse"),
    }
    default_style, mood = style_map.get(cat, ("CYBER_EXPLAINER", "curious_pulse"))
    return cat, (requested_style or default_style), mood


def check_ollama_available(host: str, model: str, timeout: float = 2.0) -> dict[str, Any]:
    """Check if local Ollama server is reachable and whether requested model is available."""
    try:
        req = urllib.request.Request(f"{host.rstrip('/')}/api/tags", method="GET")
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        models = [m.get("name", "") for m in data.get("models", [])]
        has_model = any(model == m or m.startswith(model.split(":")[0]) for m in models)
        return {"available": True, "models": models, "model_ready": has_model}
    except Exception as exc:
        return {"available": False, "models": [], "model_ready": False, "reason": str(exc)}


def _extract_keyword(text: str) -> str:
    stop = {"this", "that", "with", "from", "your", "they", "have", "what", "when", "where", "about", "into", "every", "which", "their"}
    words = [re.sub(r"[^A-Za-z0-9%$+-]", "", w) for w in text.split()]
    candidates = [w for w in words if len(w) >= 4 and w.lower() not in stop]
    return candidates[0].upper() if candidates else "KEY IDEA"


def _assign_scene_timings(scene_drafts: list[dict[str, Any]], wpm: int, target_total_sec: float | None = None) -> list[dict[str, Any]]:
    """Derive non-uniform scene timings from each scene's narration length."""
    raw_durs = [estimate_narration_duration(sc["narration_text"], wpm=wpm) for sc in scene_drafts]
    raw_sum = sum(raw_durs)
    scale = (target_total_sec / raw_sum) if (target_total_sec and raw_sum > 0) else 1.0
    # Bound scaling so speech pace stays realistic
    scale = max(0.75, min(1.30, scale))

    cursor = 0.0
    finalized: list[dict[str, Any]] = []
    for idx, (sc, rd) in enumerate(zip(scene_drafts, raw_durs), start=1):
        dur = round(max(1.5, rd * scale), 2)
        start = round(cursor, 2)
        end = round(cursor + dur, 2)
        cursor = end
        finalized.append({**sc, "scene_id": f"scene_{idx:02d}", "start_sec": start, "end_sec": end, "duration_sec": dur})
    return finalized


def _build_scene_drafts_from_beats(topic: str, category: str, style: str, mood: str, beats: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Map narrative beats onto diverse 2D + procedural 3D Remotion scene templates."""
    if category == "Science and facts":
        template_cycle = [
            "hook_3d_hero", "orbital_planet_3d", "kinetic_statement", "chart_stats",
            "animated_diagram", "orbital_planet_3d", "infographic_steps", "kinetic_statement",
            "data_pillars_3d", "cta_outro",
        ]
    elif category == "Fictional storytelling":
        template_cycle = [
            "hook_3d_hero", "story_atmosphere", "kinetic_statement", "story_atmosphere",
            "animated_diagram", "story_atmosphere", "tech_object_3d", "kinetic_statement",
            "story_atmosphere", "cta_outro",
        ]
    elif category == "Business and finance education":
        template_cycle = [
            "hook_3d_hero", "chart_stats", "data_pillars_3d", "infographic_steps",
            "animated_diagram", "kinetic_statement", "chart_stats", "data_pillars_3d",
            "infographic_steps", "cta_outro",
        ]
    else:
        template_cycle = [
            "hook_3d_hero", "kinetic_statement", "tech_object_3d", "animated_diagram",
            "chart_stats", "infographic_steps", "data_pillars_3d", "kinetic_statement",
            "tech_object_3d", "cta_outro",
        ]

    sfx_map = {
        "hook_3d_hero": "impact",
        "tech_object_3d": "whoosh",
        "orbital_planet_3d": "ambient_pulse",
        "chart_stats": "notification",
        "data_pillars_3d": "riser",
        "animated_diagram": "whoosh",
        "cta_outro": "impact",
    }
    cam_map = {
        "hook_3d_hero": "3d_orbit_push_in",
        "orbital_planet_3d": "orbital_pan_slow",
        "tech_object_3d": "macro_tilt_orbit",
        "data_pillars_3d": "rising_crane_3d",
        "chart_stats": "subtle_zoom_in",
        "animated_diagram": "pan_across_nodes",
        "story_atmosphere": "slow_drift_push",
        "cta_outro": "center_lock_pulse",
    }

    scenes: list[dict[str, Any]] = []
    n = len(beats)
    for i, beat in enumerate(beats):
        if i == 0:
            tpl = "hook_3d_hero"
        elif i == n - 1:
            tpl = "cta_outro"
        else:
            tpl = template_cycle[i % len(template_cycle)]
            if tpl in {"hook_3d_hero", "cta_outro"}:
                tpl = "kinetic_statement"

        narr = beat["narration"].strip()
        heading = beat.get("heading") or " ".join(narr.split()[:5]).rstrip(".,!?")
        kw = beat.get("keyword") or _extract_keyword(narr)
        stat = beat.get("stat", "")
        bullets = beat.get("bullets", [])

        scenes.append(
            {
                "template": tpl,
                "narration_text": narr,
                "visual_description": f"{tpl} animated visual illustrating: {heading}",
                "animation_type": "hybrid_3d" if "3d" in tpl or tpl == "hook_3d_hero" else "kinetic_2d",
                "camera_movement": cam_map.get(tpl, "smooth_push_in"),
                "background": f"{style.lower()}_gradient_grid_particles",
                "main_objects": [tpl, kw.lower()],
                "object_movement": "continuous_orbital_and_spring_motion",
                "text_overlays": {
                    "heading": heading,
                    "highlight_keyword": kw,
                    "stat_value": stat,
                    "bullets": bullets,
                },
                "transition": "zoom_through" if i == 0 else ("crossfade" if i % 2 == 1 else "wipe_up"),
                "music_cue": "build" if i == 0 else ("climax" if i == n - 2 else "steady"),
                "sfx_cue": sfx_map.get(tpl, "whoosh" if i % 2 == 1 else "none"),
            }
        )
    return scenes


def _deterministic_beats_for_topic(topic: str, category: str, short_smoke_mode: bool = False) -> tuple[str, str, list[dict[str, Any]]]:
    """Generate structured 8-10 scene script (~145-175 words) or 4-scene 15s smoke script."""
    clean_topic = topic.strip().rstrip(".")
    if short_smoke_mode:
        hook = f"Wait, why does {clean_topic} change how modern teams build software?"
        cta = "Follow for part two and deeper animated breakdowns."
        beats = [
            {"heading": "The Core Spark", "keyword": "SHIFT", "narration": hook},
            {"heading": "How It Works", "keyword": "SYSTEM", "stat": "3x", "narration": "By combining planning, tools, and verification, one loop turns slow manual tasks into a three-x advantage."},
            {"heading": "Real Impact", "keyword": "SCALE", "bullets": ["Faster cycles", "Lower cost"], "narration": "Complex workflows become reliable, repeatable systems you can test automatically."},
            {"heading": "Next Step", "keyword": "FOLLOW", "narration": cta},
        ]
        return hook, cta, beats

    if category == "Fictional storytelling":
        hook = f"At two fourteen in the morning, every single screen in the locked lab flashed the exact same warning about {clean_topic}."
        cta = "Comment what you think happened inside that vault next, and follow closely for the next chapter of this story."
        beats = [
            {"heading": "2:14 AM Signal", "keyword": "SIGNAL", "narration": hook},
            {"heading": "Empty Corridor", "keyword": "SILENCE", "narration": "Nobody had badge access to floor four since late October, yet the basement servers were pulling full industrial power."},
            {"heading": "Hidden Log", "keyword": "ARCHIVE", "stat": "47", "narration": "Inside the encrypted archive sat forty-seven timestamps, each one recorded exactly twelve minutes before a citywide grid blackout."},
            {"heading": "The Pattern", "keyword": "PATTERN", "bullets": ["Power spike", "Zero footprints", "Locked vault"], "narration": "Security logs showed zero footprints on the floor sensors, zero camera glitches, and zero external network traffic entering the building."},
            {"heading": "Turning Point", "keyword": "TRUTH", "narration": "When the lead engineer traced the local feedback loop, she realized the system was not broken at all—it was patiently waiting."},
            {"heading": "The Clue", "keyword": "ECHO", "narration": "Every twelve minutes, the drive quietly wrote a single coordinate pointing directly beneath the concrete building foundation."},
            {"heading": "Countdown", "keyword": "FINAL", "stat": "00:12", "narration": "With only twelve seconds left before the next scheduled cycle, the heavy steel vault door clicked open from the inside."},
            {"heading": "The Reveal", "keyword": "WAKE", "narration": "Standing inside the cold room was not an intruder, but an older prototype running silently on emergency backup light."},
            {"heading": "To Be Continued", "keyword": "FOLLOW", "narration": cta},
        ]
        return hook, cta, beats

    if category == "Science and facts":
        hook = f"Most people picture {clean_topic} completely backwards, yet modern physics reveals something far stranger beneath the surface."
        cta = "Save this visual breakdown for later and follow along for daily science explainers."
        beats = [
            {"heading": "Common Myth", "keyword": "PHYSICS", "narration": hook},
            {"heading": "Extreme Scale", "keyword": "GRAVITY", "stat": "10^9", "narration": f"At cosmic scale, {clean_topic} bends both space and time so sharply that all of our everyday intuition breaks down immediately."},
            {"heading": "Fact One: Speed", "keyword": "LIGHT", "narration": "First, nothing can escape once it crosses the critical boundary where escape velocity exceeds the speed of light."},
            {"heading": "Fact Two: Time Drift", "keyword": "TIME", "bullets": ["Stronger pull", "Slower clocks"], "narration": "Second, atomic clocks tick measurably slower near intense gravity wells compared to identical clocks floating in deep space."},
            {"heading": "Fact Three: Hidden Energy", "keyword": "ENERGY", "stat": "40%", "narration": "Third, superheated swirling matter around the outer edge converts up to forty percent of its mass into pure radiant energy."},
            {"heading": "Fact Four: Ripples", "keyword": "WAVES", "narration": "Fourth, massive collisions shake the fabric of spacetime itself, sending faint gravitational ripples across billions of light years."},
            {"heading": "Fact Five: Information", "keyword": "ENTROPY", "narration": "And fifth, quantum theory suggests the outer boundary still encodes every single bit of information that ever falls inside."},
            {"heading": "Why It Matters", "keyword": "COSMOS", "narration": f"Understanding {clean_topic} forces modern physics to bridge general relativity and quantum mechanics into one unified framework."},
            {"heading": "Save & Follow", "keyword": "FOLLOW", "narration": cta},
        ]
        return hook, cta, beats

    if category == "Business and finance education":
        hook = f"Most builders misunderstand how {clean_topic} actually compounds value quietly behind the scenes over time."
        cta = "Save this practical framework and follow for clear business breakdowns every single week."
        beats = [
            {"heading": "The Real Engine", "keyword": "MARGIN", "narration": hook},
            {"heading": "Revenue vs Profit", "keyword": "CASHFLOW", "stat": "80%", "narration": "Top-line revenue always grabs flashy headlines, yet long-term survival depends strictly on gross margin and reliable cash conversion."},
            {"heading": "Step One: Acquisition", "keyword": "CAC", "bullets": ["Targeted reach", "Clear problem", "Fast onboarding"], "narration": "First, a durable business keeps customer acquisition cost well below the lifetime value generated by each active customer."},
            {"heading": "Step Two: Retention", "keyword": "RETENTION", "stat": "5x", "narration": "Keeping an existing customer happy costs roughly five times less than constantly replacing users who churn away early."},
            {"heading": "Unit Economics", "keyword": "UNIT", "narration": "Once every individual transaction generates positive contribution margin, scale accelerates growth instead of burning through cash reserves."},
            {"heading": "Distribution Moat", "keyword": "MOAT", "narration": "Over time, deep workflow integration, brand trust, and switching costs protect pricing power against copycat competitors."},
            {"heading": "Capital Discipline", "keyword": "SCALE", "narration": "Reinvesting healthy profits directly into product automation widens that competitive advantage every single quarter."},
            {"heading": "Key Takeaway", "keyword": "COMPOUND", "narration": f"That is why mastering {clean_topic} is far less about short-term hype and much more about disciplined unit math."},
            {"heading": "Save & Follow", "keyword": "FOLLOW", "narration": cta},
        ]
        return hook, cta, beats

    # Technology / Educational / Mixed default (~175 words -> ~66-72 seconds in Piper)
    hook = f"{clean_topic} is transforming modern engineering faster than most developers realize—here is how the shift actually works."
    cta = "Save this animated guide for your team and follow along for the next deep dive."
    beats = [
        {"heading": "The Paradigm Shift", "keyword": "SHIFT", "narration": hook},
        {"heading": "Old Bottleneck", "keyword": "MANUAL", "stat": "70%", "narration": "For decades, software teams spent nearly seventy percent of their week manually gluing repetitive steps and scripts together by hand."},
        {"heading": "Core Architecture", "keyword": "LOOP", "bullets": ["Plan steps", "Run tools", "Verify output"], "narration": f"With {clean_topic}, the system plans concrete steps, executes real tools, and verifies its own output inside one tight feedback loop."},
        {"heading": "Feedback & Memory", "keyword": "CONTEXT", "narration": "Instead of guessing blindly in a single pass, each iteration feeds verified runtime errors and state directly into the next decision."},
        {"heading": "Speed Multiplier", "keyword": "3X FASTER", "stat": "3x", "narration": "That self-correcting architecture cuts iteration time dramatically while catching subtle integration bugs before code ever ships."},
        {"heading": "Human Leverage", "keyword": "ARCHITECT", "narration": "Your daily role shifts away from typing boilerplate syntax toward designing clear constraints, automated tests, and system architecture."},
        {"heading": "Where It Breaks", "keyword": "GUARDRAILS", "narration": "However, without strict schemas, sandboxing, and deterministic validation, small reasoning mistakes still compound rapidly across files."},
        {"heading": "Winning Pattern", "keyword": "SYSTEMS", "narration": "The strongest engineering teams pair fast autonomous loops with rigorous quality gates to ship reliable software in half the time."},
        {"heading": "Save & Follow", "keyword": "FOLLOW", "narration": cta},
    ]
    return hook, cta, beats


def _beats_from_custom_script(topic: str, script_text: str) -> tuple[str, str, list[dict[str, Any]]]:
    sentences = [s.strip() for s in re.split(r"(?<=[.!?])\s+|\n+", script_text.strip()) if s.strip()]
    if not sentences:
        sentences = [f"{topic} explained simply."]
    # Group into 4 to 10 scenes
    if len(sentences) <= 10:
        groups = sentences
    else:
        chunk_sz = max(1, (len(sentences) + 9) // 10)
        groups = [" ".join(sentences[i : i + chunk_sz]) for i in range(0, len(sentences), chunk_sz)]

    beats = []
    for idx, grp in enumerate(groups):
        beats.append(
            {
                "heading": " ".join(grp.split()[:5]).rstrip(".,!?"),
                "keyword": _extract_keyword(grp),
                "narration": grp,
            }
        )
    return beats[0]["narration"], beats[-1]["narration"], beats


def _plan_with_ollama(
    topic: str,
    category: str,
    style: str,
    mood: str,
    host: str,
    model: str,
    target_duration_sec: float,
    timeout: int,
) -> dict[str, Any] | None:
    prompt = (
        f"Create an engaging 60-90 second vertical animated explainer video plan on: '{topic}'.\n"
        f"Category: {category}. Target 8 to 10 scenes, 140 to 180 words total narration.\n"
        "Return strict JSON with keys: topic_summary, target_audience, hook, ending_cta, "
        "scenes (list of objects with heading, keyword, stat, bullets, narration).\n"
        f"Aim for total narration around {int(target_duration_sec * 2.4)} words."
    )
    payload = json.dumps({"model": model, "prompt": prompt, "format": "json", "stream": False}).encode("utf-8")
    req = urllib.request.Request(
        f"{host.rstrip('/')}/api/generate",
        data=payload,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            outer = json.loads(resp.read().decode("utf-8"))
        inner = json.loads(outer.get("response", "{}"))
        raw_scenes = inner.get("scenes", [])
        if len(raw_scenes) < 4:
            return None
        beats = []
        for rs in raw_scenes[:12]:
            narr = str(rs.get("narration", "")).strip()
            if not narr:
                continue
            beats.append(
                {
                    "heading": str(rs.get("heading", ""))[:42],
                    "keyword": str(rs.get("keyword", ""))[:18] or _extract_keyword(narr),
                    "stat": str(rs.get("stat", ""))[:12],
                    "bullets": [str(b)[:30] for b in rs.get("bullets", [])[:3]],
                    "narration": narr,
                }
            )
        if len(beats) < 4:
            return None
        return {
            "topic_summary": str(inner.get("topic_summary") or f"Animated explainer on {topic}"),
            "target_audience": str(inner.get("target_audience") or "Curious learners and short-form viewers"),
            "hook": str(inner.get("hook") or beats[0]["narration"]),
            "ending_cta": str(inner.get("ending_cta") or beats[-1]["narration"]),
            "beats": beats,
        }
    except Exception as exc:
        logger.warning("Ollama generation failed (%s); falling back cleanly.", exc)
        return None


def generate_plan_and_storyboard(
    topic: str,
    project_id: str | None = None,
    custom_script: str | None = None,
    category: str | None = None,
    style: str | None = None,
    music_mood: str | None = None,
    target_duration_sec: float = 70.0,
    prefer_ollama: bool = True,
) -> dict[str, Any]:
    """Produce a schema-validated plan + storyboard JSON from topic or custom script."""
    settings = load_settings()
    planner_cfg = settings.get("planner", {})
    wpm = int(settings.get("tts", {}).get("speaking_rate_wpm", 150))

    pid = project_id or f"reel_{dt.datetime.now(dt.timezone.utc).strftime('%Y%m%d_%H%M%S')}"
    resolved_cat, resolved_style, default_mood = infer_category_and_style(topic, category, style)
    resolved_mood = music_mood or default_mood

    provider_used = "deterministic_fallback"
    topic_summary = f"Visual animated breakdown of {topic.strip()}."
    target_audience = "Curious mobile learners, creators, and professionals"
    beats: list[dict[str, Any]]

    if custom_script and custom_script.strip():
        provider_used = "user_script"
        hook, cta, beats = _beats_from_custom_script(topic, custom_script)
    else:
        ollama_used = False
        if prefer_ollama and target_duration_sec >= 30.0:
            host = str(planner_cfg.get("ollama_host", "http://localhost:11434"))
            model = str(planner_cfg.get("ollama_model", "llama3.2:3b"))
            avail = check_ollama_available(host, model)
            if avail.get("available") and avail.get("model_ready"):
                ai_res = _plan_with_ollama(
                    topic, resolved_cat, resolved_style, resolved_mood,
                    host, model, target_duration_sec, int(planner_cfg.get("timeout_sec", 45)),
                )
                if ai_res:
                    provider_used = "ollama"
                    topic_summary = ai_res["topic_summary"]
                    target_audience = ai_res["target_audience"]
                    hook = ai_res["hook"]
                    cta = ai_res["ending_cta"]
                    beats = ai_res["beats"]
                    ollama_used = True
            else:
                logger.info("No local Ollama model ready (%s); using deterministic template fallback.", avail.get("reason", "model missing"))

        if not ollama_used:
            short_smoke = target_duration_sec <= 25.0
            hook, cta, beats = _deterministic_beats_for_topic(topic, resolved_cat, short_smoke_mode=short_smoke)
            if target_duration_sec <= 12.0:
                beats = [beats[0], beats[1], beats[-1]]

    scene_drafts = _build_scene_drafts_from_beats(topic, resolved_cat, resolved_style, resolved_mood, beats)
    scenes = _assign_scene_timings(scene_drafts, wpm=wpm, target_total_sec=target_duration_sec)
    narration_script = " ".join(sc["narration_text"] for sc in scenes)
    word_count = len([w for w in re.split(r"\s+", narration_script.strip()) if w])
    total_dur = round(scenes[-1]["end_sec"], 2)

    storyboard = {
        "project_id": pid,
        "topic": topic.strip(),
        "topic_summary": topic_summary,
        "target_audience": target_audience,
        "category": resolved_cat,
        "style": resolved_style,
        "provider_used": provider_used,
        "hook": hook,
        "narration_script": narration_script,
        "word_count": word_count,
        "estimated_duration_sec": total_dur,
        "music_mood": resolved_mood,
        "ending_cta": cta,
        "scenes": scenes,
    }
    validate_storyboard(storyboard)
    return storyboard


def align_storyboard_to_audio_duration(storyboard: dict[str, Any], actual_audio_duration: float) -> dict[str, Any]:
    """Scale scene durations proportionally to match actual TTS audio length cleanly."""
    scenes = storyboard.get("scenes", [])
    if not scenes or actual_audio_duration <= 1.0:
        return storyboard
    # Add 0.6s outro tail after narration finishes
    target_total = round(actual_audio_duration + 0.6, 2)
    cur_total = sum(float(s["duration_sec"]) for s in scenes)
    if cur_total <= 0:
        return storyboard
    ratio = target_total / cur_total

    cursor = 0.0
    updated_scenes = []
    for idx, sc in enumerate(scenes):
        if idx == len(scenes) - 1:
            dur = round(max(1.2, target_total - cursor), 2)
        else:
            dur = round(max(1.2, float(sc["duration_sec"]) * ratio), 2)
        start = round(cursor, 2)
        end = round(cursor + dur, 2)
        cursor = end
        updated_scenes.append({**sc, "start_sec": start, "end_sec": end, "duration_sec": dur})

    storyboard["scenes"] = updated_scenes
    storyboard["estimated_duration_sec"] = round(cursor, 2)
    validate_storyboard(storyboard)
    return storyboard
