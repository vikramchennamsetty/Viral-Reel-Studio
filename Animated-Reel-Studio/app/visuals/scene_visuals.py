"""Scene-aware visual brief, prompt synthesis, CC0 lookup, and procedural illustration engine."""

from __future__ import annotations

import datetime as dt
import hashlib
import json
import math
import os
import re
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image, ImageDraw

from app.common import STUDIO_ROOT, get_logger

logger = get_logger("scene_visuals")

STYLE_PALETTES: dict[str, dict[str, str]] = {
    "CYBER_EXPLAINER": {
        "bg_primary": "#070B19",
        "bg_secondary": "#0F1B3D",
        "accent_primary": "#00E5FF",
        "accent_secondary": "#FFB300",
        "text_primary": "#F8FAFC",
        "text_muted": "#94A3B8",
    },
    "COSMIC_SCIENCE": {
        "bg_primary": "#04030D",
        "bg_secondary": "#190B33",
        "accent_primary": "#A855F7",
        "accent_secondary": "#38BDF8",
        "text_primary": "#F8FAFC",
        "text_muted": "#CBD5E1",
    },
    "FINANCE_CLEAN": {
        "bg_primary": "#081412",
        "bg_secondary": "#0F2924",
        "accent_primary": "#10B981",
        "accent_secondary": "#F59E0B",
        "text_primary": "#ECFDF5",
        "text_muted": "#A7F3D0",
    },
    "MYSTERY_NOIR": {
        "bg_primary": "#0A090C",
        "bg_secondary": "#1E141B",
        "accent_primary": "#F43F5E",
        "accent_secondary": "#FBBF24",
        "text_primary": "#F8FAFC",
        "text_muted": "#9CA3AF",
    },
}

# Keyword -> semantic visual motif definitions (zero external paid APIs)
MOTIF_CATALOG: list[dict[str, Any]] = [
    {
        "motif": "neural_network",
        "keywords": {"ai", "agent", "agents", "neural", "brain", "intelligence", "model", "llm", "reasoning", "context", "memory"},
        "environment": "deep luminous neural lattice chamber with interconnected synaptic nodes",
        "subjects": ["glowing neural nodes", "weighted synaptic arcs", "context signal pulse"],
        "visual_kind": "diagram_nodes",
    },
    {
        "motif": "code_loop",
        "keywords": {"code", "software", "developer", "developers", "script", "scripts", "loop", "manual", "automation", "tool", "tools", "shift", "pipeline"},
        "environment": "clean cybernetic engineering workspace with modular loop geometry",
        "subjects": ["layered terminal brackets", "feedback loop ring", "execution node triad"],
        "visual_kind": "3d_stage",
    },
    {
        "motif": "orbital_cosmos",
        "keywords": {"space", "cosmic", "cosmos", "planet", "universe", "star", "galaxy", "orbit", "light", "quantum"},
        "environment": "expansive deep-space astronomical field with volumetric starlight",
        "subjects": ["celestial sphere", "elliptical orbital ring", "photon wave arcs"],
        "visual_kind": "3d_stage",
    },
    {
        "motif": "gravity_waves",
        "keywords": {"gravity", "black", "hole", "spacetime", "wave", "waves", "ripples", "energy", "entropy", "physics"},
        "environment": "warped spacetime curvature grid surrounding a luminous event horizon",
        "subjects": ["gravitational ripple rings", "spacetime grid depression", "radiant core"],
        "visual_kind": "3d_stage",
    },
    {
        "motif": "growth_chart",
        "keywords": {"revenue", "profit", "margin", "cashflow", "growth", "scale", "3x", "70%", "80%", "5x", "compound", "retention", "unit", "economics", "stat"},
        "environment": "precision dark-glass telemetry studio with upward analytical vector grid",
        "subjects": ["ascending geometric bars", "compound trajectory curve", "metric highlight beacon"],
        "visual_kind": "chart_telemetry",
    },
    {
        "motif": "shield_guardrails",
        "keywords": {"guardrail", "guardrails", "security", "safe", "safety", "verify", "verified", "validation", "schema", "sandbox", "trust", "protect", "moat"},
        "environment": "fortified hexagonal perimeter grid with layered verification planes",
        "subjects": ["geometric shield frame", "interlocking validation rings", "integrity lock"],
        "visual_kind": "diagram_nodes",
    },
    {
        "motif": "vault_mystery",
        "keywords": {"vault", "locked", "signal", "corridor", "archive", "echo", "shadow", "midnight", "secret", "prototype", "intruder", "floor", "warning"},
        "environment": "moody noir architectural corridor illuminated by a sharp directional beam",
        "subjects": ["vault door ring", "directional light shaft", "encrypted waveform trace"],
        "visual_kind": "story_illustration",
    },
    {
        "motif": "clock_time",
        "keywords": {"time", "clock", "clocks", "minutes", "seconds", "morning", "hour", "timeline", "history", "future", "faster", "speed"},
        "environment": "chronometric concentric dial chamber with sweeping harmonic ticks",
        "subjects": ["concentric dial arcs", "sweeping tempo vector", "phase markers"],
        "visual_kind": "step_cards",
    },
    {
        "motif": "architecture_nodes",
        "keywords": {"system", "systems", "architecture", "architect", "framework", "pattern", "steps", "workflow", "process", "structure"},
        "environment": "clean isometric blueprint space with aligned architectural strata",
        "subjects": ["layered blueprint cards", "bus connector spine", "structured pillar blocks"],
        "visual_kind": "step_cards",
    },
    {
        "motif": "cta_beacon",
        "keywords": {"follow", "save", "subscribe", "share", "comment", "part", "guide", "breakdown"},
        "environment": "high-contrast spotlight stage radiating focused directional energy",
        "subjects": ["concentric signal halo", "upward chevron framing", "warm accent rim"],
        "visual_kind": "kinetic_showcase",
    },
]

LIGHTING_MODES = [
    "top_left_cyan_rim_with_soft_ambient",
    "zenith_spotlight_with_subtle_vignette",
    "diagonal_key_beam_with_contrast_edge",
    "low_horizon_bloom_with_crisp_foreground",
    "dual_split_accent_rim_lighting",
]

CAMERA_FRAMINGS = [
    "centered_vertical_hero_frame",
    "three_quarter_isometric_depth_frame",
    "upper_third_focal_with_caption_clearance",
    "symmetric_architectural_elevation",
    "dynamic_low_angle_perspective",
]


def _hex_to_rgb(hex_color: str) -> tuple[int, int, int]:
    h = hex_color.lstrip("#")
    if len(h) != 6:
        return (12, 18, 36)
    return (int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16))


def _mix_rgb(c1: tuple[int, int, int], c2: tuple[int, int, int], t: float) -> tuple[int, int, int]:
    t = max(0.0, min(1.0, t))
    return (
        int(c1[0] + (c2[0] - c1[0]) * t),
        int(c1[1] + (c2[1] - c1[1]) * t),
        int(c1[2] + (c2[2] - c1[2]) * t),
    )


def _tokenize(text: str) -> list[str]:
    return [w.lower() for w in re.findall(r"[A-Za-z0-9%]+", text or "") if len(w) >= 2]


def build_reel_visual_identity(
    project_id: str,
    style: str,
    category: str,
    topic: str,
) -> dict[str, Any]:
    """Build a consistent theme/palette identity shared across all scenes of a reel."""
    palette = dict(STYLE_PALETTES.get(style, STYLE_PALETTES["CYBER_EXPLAINER"]))
    seed_hex = hashlib.sha256(f"{project_id}:{style}:{category}:{topic}".encode("utf-8")).hexdigest()[:12]
    grid_map = {
        "CYBER_EXPLAINER": "precision_circuit_grid",
        "COSMIC_SCIENCE": "deep_starfield_constellation",
        "FINANCE_CLEAN": "telemetry_ledger_grid",
        "MYSTERY_NOIR": "volumetric_noir_slats",
    }
    return {
        "theme_id": f"{style.lower()}_{seed_hex}",
        "style": style,
        "category": category,
        "topic": topic,
        "palette": palette,
        "grid_language": grid_map.get(style, "precision_circuit_grid"),
        "continuity_rule": "Shared palette, safe bottom caption clearance (>=290px), and cohesive lighting temperature across all scenes.",
        "seed_hex": seed_hex,
    }


def match_captions_to_scene(
    scene: dict[str, Any],
    cues: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """Return exact subtitle cues whose timestamps overlap the scene's start/end span."""
    s_start = float(scene.get("start_sec", 0.0))
    s_end = float(scene.get("end_sec", 0.0))
    matched: list[dict[str, Any]] = []
    for cue in cues:
        c_start = float(cue.get("start", 0.0))
        c_end = float(cue.get("end", 0.0))
        # Overlap check with small epsilon boundary tolerance
        if c_end > (s_start + 0.03) and c_start < (s_end - 0.03):
            matched.append(
                {
                    "start": round(c_start, 3),
                    "end": round(c_end, 3),
                    "text": str(cue.get("text", "")).strip(),
                }
            )
    return matched


def _select_scene_motif(
    scene: dict[str, Any],
    matched_captions: list[dict[str, Any]],
    category: str,
    scene_index: int,
    total_scenes: int,
    used_motifs: list[str],
) -> dict[str, Any]:
    """Choose the best-fitting semantic visual motif without repeating identical generic backgrounds."""
    overlays = scene.get("text_overlays", {}) or {}
    caption_blob = " ".join(c.get("text", "") for c in matched_captions)
    combined_text = " ".join(
        [
            str(scene.get("narration_text", "")),
            caption_blob,
            str(overlays.get("heading", "")),
            str(overlays.get("highlight_keyword", "")),
            str(overlays.get("stat_value", "")),
            " ".join(str(b) for b in (overlays.get("bullets") or [])),
        ]
    )
    tokens = set(_tokenize(combined_text))
    tpl = str(scene.get("template", "kinetic_statement"))

    if scene_index == total_scenes - 1 or tpl == "cta_outro":
        for entry in MOTIF_CATALOG:
            if entry["motif"] == "cta_beacon":
                return entry

    scored: list[tuple[float, dict[str, Any]]] = []
    for entry in MOTIF_CATALOG:
        if entry["motif"] == "cta_beacon":
            continue
        overlap = len(tokens & entry["keywords"])
        bonus = 0.0
        if tpl == "chart_stats" and entry["motif"] == "growth_chart":
            bonus += 2.5
        elif tpl == "orbital_planet_3d" and entry["motif"] in {"orbital_cosmos", "gravity_waves"}:
            bonus += 2.5
        elif tpl == "story_atmosphere" and entry["motif"] == "vault_mystery":
            bonus += 2.5
        elif tpl in {"animated_diagram", "infographic_steps"} and entry["motif"] in {"architecture_nodes", "shield_guardrails"}:
            bonus += 1.2
        elif category == "Science and facts" and entry["motif"] in {"orbital_cosmos", "gravity_waves"}:
            bonus += 0.6
        elif category == "Fictional storytelling" and entry["motif"] == "vault_mystery":
            bonus += 0.6
        elif category == "Business and finance education" and entry["motif"] == "growth_chart":
            bonus += 0.6

        # Penalize repeating the immediately preceding motif or repeating >1 times in the same reel
        repeat_penalty = 0.0
        if used_motifs and used_motifs[-1] == entry["motif"]:
            repeat_penalty += 3.0
        elif used_motifs.count(entry["motif"]) >= 2:
            repeat_penalty += 2.0

        scored.append((overlap + bonus - repeat_penalty, entry))

    scored.sort(key=lambda item: item[0], reverse=True)
    best_score, best_entry = scored[0]
    if best_score <= 0.0:
        # Deterministic rotation across category-coherent motifs so unrelated scenes remain distinct
        non_cta = [m for m in MOTIF_CATALOG if m["motif"] != "cta_beacon"]
        fallback_entry = non_cta[(scene_index * 3 + len(used_motifs)) % len(non_cta)]
        if used_motifs and fallback_entry["motif"] == used_motifs[-1]:
            fallback_entry = non_cta[(scene_index * 3 + 1) % len(non_cta)]
        return fallback_entry
    return best_entry


def build_scene_visual_brief(
    scene: dict[str, Any],
    matched_captions: list[dict[str, Any]],
    scene_index: int,
    total_scenes: int,
    topic: str,
    category: str,
    style: str,
    reel_identity: dict[str, Any],
    used_motifs: list[str] | None = None,
) -> dict[str, Any]:
    """Generate a complete, unique scene-level visual brief & image prompt grounded in narration and captions."""
    used = used_motifs if used_motifs is not None else []
    motif_spec = _select_scene_motif(scene, matched_captions, category, scene_index, total_scenes, used)
    motif = motif_spec["motif"]
    overlays = scene.get("text_overlays", {}) or {}
    heading = str(overlays.get("heading", "")).strip()
    keyword = str(overlays.get("highlight_keyword", "")).strip()
    stat_val = str(overlays.get("stat_value", "")).strip()
    bullets = [str(b).strip() for b in (overlays.get("bullets") or []) if str(b).strip()]

    narration = str(scene.get("narration_text", "")).strip()
    caption_phrases = [c["text"] for c in matched_captions if c.get("text")]
    caption_summary = " | ".join(caption_phrases[:3]) if caption_phrases else heading

    stop = {"this", "that", "with", "from", "your", "they", "have", "what", "when", "where", "about", "into", "every", "which", "their", "there", "more", "than"}
    raw_terms = _tokenize(f"{narration} {caption_summary} {keyword}")
    context_keywords: list[str] = []
    for tok in raw_terms:
        if tok not in stop and len(tok) >= 3 and tok not in context_keywords:
            context_keywords.append(tok)
        if len(context_keywords) >= 6:
            break
    if not context_keywords:
        context_keywords = [motif.replace("_", " "), style.lower()]

    lighting = LIGHTING_MODES[scene_index % len(LIGHTING_MODES)]
    framing = CAMERA_FRAMINGS[(scene_index + (1 if scene_index > 0 else 0)) % len(CAMERA_FRAMINGS)]
    palette = reel_identity["palette"]

    prompt_parts = [
        f"Vertical 9:16 editorial motion-graphics scene ({scene['scene_id']}, beat {scene_index + 1}/{total_scenes}) for '{topic}'.",
        f"Context from narration & captions: \"{caption_summary}\" ({heading}).",
        f"Environment: {motif_spec['environment']}.",
        f"Primary visual subjects: {', '.join(motif_spec['subjects'])}; key concepts: {', '.join(context_keywords)}.",
    ]
    if stat_val:
        prompt_parts.append(f"Visual emphasis on metric {stat_val}.")
    if bullets:
        prompt_parts.append(f"Structured elements representing: {', '.join(bullets)}.")
    prompt_parts.append(
        f"Theme continuity ({reel_identity['theme_id']}): primary {palette['bg_primary']}, secondary {palette['bg_secondary']}, "
        f"accents {palette['accent_primary']} & {palette['accent_secondary']}; lighting={lighting}; framing={framing}; clean bottom caption clearance."
    )
    visual_prompt = " ".join(prompt_parts)
    negative_prompt = (
        "blurry, watermark, stock-logo, unrelated subject, bright white blown-out lower third, "
        "cluttered illegible text, duplicated previous frame"
    )
    bg_signature = f"{style.lower()}_{motif}_s{scene_index + 1:02d}_{hashlib.sha1(visual_prompt.encode('utf-8')).hexdigest()[:8]}"

    return {
        "scene_id": scene["scene_id"],
        "scene_index": scene_index,
        "start_sec": float(scene["start_sec"]),
        "end_sec": float(scene["end_sec"]),
        "duration_sec": float(scene["duration_sec"]),
        "template": scene["template"],
        "narration_text": narration,
        "matched_captions": matched_captions,
        "caption_keywords": context_keywords,
        "highlight_keyword": keyword,
        "motif": motif,
        "visual_kind": motif_spec["visual_kind"],
        "environment": motif_spec["environment"],
        "subjects": list(motif_spec["subjects"]),
        "lighting": lighting,
        "camera_framing": framing,
        "visual_prompt": visual_prompt,
        "negative_prompt": negative_prompt,
        "background_signature": bg_signature,
        "theme_id": reel_identity["theme_id"],
    }


def _find_matching_cc0_asset(brief: dict[str, Any], catalog_path: Path | None = None) -> dict[str, Any] | None:
    """Strictly match an optional local CC0 visual catalog without substituting unrelated assets."""
    cat_file = catalog_path or (STUDIO_ROOT / "assets" / "visuals" / "catalog.json")
    if not cat_file.exists():
        return None
    try:
        catalog = json.loads(cat_file.read_text(encoding="utf-8"))
    except Exception:
        return None

    scene_tokens = set(brief.get("caption_keywords", [])) | {brief.get("motif", "")}
    best_item: dict[str, Any] | None = None
    best_score = 0
    for item in catalog.get("assets", []):
        tags = {str(t).lower() for t in item.get("tags", [])}
        motif_match = str(item.get("motif", "")).lower() == brief.get("motif", "").lower()
        overlap = len(scene_tokens & tags)
        score = overlap + (2 if motif_match else 0)
        if score < 2:
            # Strict rule: never silently substitute unrelated CC0 assets
            continue
        rel_path = item.get("path", "")
        candidate = (STUDIO_ROOT / "assets" / rel_path).resolve()
        if not candidate.exists() or not candidate.is_file():
            continue
        if score > best_score:
            best_score = score
            best_item = {
                "path": candidate,
                "source": item.get("source", "curated_cc0_catalog"),
                "license": item.get("license", "CC0-1.0"),
                "attribution": item.get("attribution", "None required"),
                "match_score": score,
            }
    return best_item


def _render_scene_backdrop_png(
    brief: dict[str, Any],
    reel_identity: dict[str, Any],
    out_path: Path,
    width: int = 720,
    height: int = 1280,
) -> None:
    """Synthesize a crisp, unique, motif-aware vertical backdrop PNG using NumPy + Pillow."""
    palette = reel_identity["palette"]
    c_bg1 = _hex_to_rgb(palette["bg_primary"])
    c_bg2 = _hex_to_rgb(palette["bg_secondary"])
    c_acc1 = _hex_to_rgb(palette["accent_primary"])
    c_acc2 = _hex_to_rgb(palette["accent_secondary"])

    s_idx = int(brief.get("scene_index", 0))
    motif = str(brief.get("motif", "architecture_nodes"))
    seed_int = int(hashlib.sha256(brief["visual_prompt"].encode("utf-8")).hexdigest()[:8], 16)
    rng = np.random.default_rng(seed_int)

    # 1. Per-scene directional radial gradient backdrop
    yy, xx = np.mgrid[0:height, 0:width].astype(np.float32)
    nx = xx / max(1, width - 1)
    ny = yy / max(1, height - 1)

    focus_x = 0.28 + 0.44 * ((s_idx * 0.37) % 1.0)
    focus_y = 0.24 + 0.28 * ((s_idx * 0.53) % 1.0)
    dist = np.sqrt(((nx - focus_x) * 1.15) ** 2 + ((ny - focus_y) * 1.65) ** 2)
    glow = np.clip(1.0 - dist * 1.05, 0.0, 1.0) ** 1.7

    # Subtle secondary warm/accent glow opposite primary glow
    sec_x = 1.0 - focus_x
    sec_y = 0.62 - 0.15 * (s_idx % 2)
    dist2 = np.sqrt(((nx - sec_x) * 1.3) ** 2 + ((ny - sec_y) * 1.8) ** 2)
    glow2 = np.clip(1.0 - dist2 * 1.35, 0.0, 1.0) ** 2.2

    base = np.zeros((height, width, 3), dtype=np.float32)
    for ch in range(3):
        base[:, :, ch] = (
            c_bg1[ch] * (1.0 - glow * 0.85)
            + c_bg2[ch] * (glow * 0.85)
            + c_acc1[ch] * (glow * 0.18)
            + c_acc2[ch] * (glow2 * 0.11)
        )
    # Bottom safe readability scrim so subtitles always pop cleanly
    bottom_scrim = np.clip((ny - 0.62) / 0.38, 0.0, 1.0) * 0.45
    for ch in range(3):
        base[:, :, ch] = base[:, :, ch] * (1.0 - bottom_scrim) + c_bg1[ch] * bottom_scrim

    img = Image.fromarray(np.clip(base, 0, 255).astype(np.uint8), mode="RGB").convert("RGBA")
    overlay = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    draw = ImageDraw.Draw(overlay)

    cx = int(width * focus_x)
    cy = int(height * 0.42)

    # 2. Motif-specific procedural architectural/illustrative vector art
    if motif in {"orbital_cosmos", "gravity_waves"}:
        # Elliptical orbital rings, curvature arcs, and star constellation
        for r_idx in range(1, 6):
            rx = 110 + r_idx * 74
            ry = int(rx * (0.42 if motif == "gravity_waves" else 0.56))
            col = c_acc1 if r_idx % 2 == 1 else c_acc2
            alpha = max(25, 110 - r_idx * 14)
            draw.ellipse([cx - rx, cy - ry, cx + rx, cy + ry], outline=(*col, alpha), width=2)
        for _ in range(36):
            sx = int(rng.integers(24, width - 24))
            sy = int(rng.integers(40, int(height * 0.78)))
            sr = int(rng.integers(2, 5))
            draw.ellipse([sx - sr, sy - sr, sx + sr, sy + sr], fill=(*c_acc2, 135))
    elif motif in {"neural_network", "architecture_nodes"}:
        # Connected graph nodes and circuit spines
        pts = [(int(rng.integers(90, width - 90)), int(rng.integers(180, int(height * 0.72)))) for _ in range(9)]
        for i in range(len(pts)):
            for j in range(i + 1, min(len(pts), i + 3)):
                draw.line([pts[i], pts[j]], fill=(*c_acc1, 72), width=2)
        for idx, (px, py) in enumerate(pts):
            col = c_acc2 if idx % 3 == 0 else c_acc1
            draw.ellipse([px - 14, py - 14, px + 14, py + 14], outline=(*col, 140), width=2)
            draw.ellipse([px - 5, py - 5, px + 5, py + 5], fill=(*col, 185))
    elif motif == "growth_chart":
        # Ascending geometric columns and trend line
        base_y = int(height * 0.70)
        bar_heights = [120, 175, 240, 310, 410]
        trend_pts = []
        for idx, bh in enumerate(bar_heights):
            bx = 85 + idx * 118
            col = c_acc2 if idx >= 3 else c_acc1
            draw.rounded_rectangle([bx, base_y - bh, bx + 76, base_y], radius=12, fill=(*col, 42), outline=(*col, 110), width=2)
            trend_pts.append((bx + 38, base_y - bh - 26))
        draw.line(trend_pts, fill=(*c_acc2, 175), width=4)
    elif motif == "shield_guardrails":
        # Fortified hexagonal verification lattice
        for ring in range(1, 5):
            r = 85 + ring * 68
            poly = [
                (cx + int(r * math.cos(math.radians(60 * k - 30))), cy + int(r * math.sin(math.radians(60 * k - 30))))
                for k in range(6)
            ]
            col = c_acc1 if ring % 2 == 1 else c_acc2
            draw.polygon(poly, outline=(*col, max(35, 130 - ring * 20)), width=3)
    elif motif == "vault_mystery":
        # Moody directional light shaft + concentric vault door arcs
        beam = [(int(width * 0.12), 0), (int(width * 0.52), 0), (int(width * 0.92), height), (int(width * 0.25), height)]
        draw.polygon(beam, fill=(*c_acc1, 24))
        for r in (130, 210, 290):
            draw.arc([cx - r, cy - r, cx + r, cy + r], start=25 + s_idx * 20, end=295 + s_idx * 20, fill=(*c_acc2, 105), width=4)
    elif motif == "clock_time":
        # Chronometric concentric ticks
        for deg in range(0, 360, 15):
            rad = math.radians(deg)
            r1 = 220 if deg % 45 == 0 else 242
            r2 = 265
            draw.line(
                [(cx + int(r1 * math.cos(rad)), cy + int(r1 * math.sin(rad))), (cx + int(r2 * math.cos(rad)), cy + int(r2 * math.sin(rad)))],
                fill=(*c_acc1, 115),
                width=3 if deg % 45 == 0 else 2,
            )
        draw.arc([cx - 195, cy - 195, cx + 195, cy + 195], start=-60, end=140, fill=(*c_acc2, 145), width=5)
    elif motif == "cta_beacon":
        # High-energy spotlight rings & subtle upward chevron rays
        for r_idx in range(1, 5):
            r = 95 * r_idx
            col = c_acc2 if r_idx % 2 == 0 else c_acc1
            draw.ellipse([cx - r, cy - r, cx + r, cy + r], outline=(*col, max(30, 130 - r_idx * 22)), width=3)
    else:
        # code_loop / default: modular loop arcs & horizontal telemetry lines
        for y in range(160, int(height * 0.76), 64):
            draw.line([(48, y), (width - 48, y)], fill=(*c_acc1, 26), width=1)
        draw.arc([cx - 210, cy - 210, cx + 210, cy + 210], start=20, end=310, fill=(*c_acc1, 110), width=5)
        draw.arc([cx - 150, cy - 150, cx + 150, cy + 150], start=190, end=470, fill=(*c_acc2, 110), width=4)

    composed = Image.alpha_composite(img, overlay).convert("RGB")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    composed.save(out_path, format="PNG", optimize=True)


def _render_safe_fallback_png(
    brief: dict[str, Any],
    reel_identity: dict[str, Any],
    out_path: Path,
    width: int = 720,
    height: int = 1280,
) -> None:
    """Render a minimal style-consistent fallback PNG when primary visual generation/lookup fails."""
    palette = reel_identity["palette"]
    c1 = _hex_to_rgb(palette["bg_primary"])
    c2 = _hex_to_rgb(palette["bg_secondary"])
    acc = _hex_to_rgb(palette["accent_primary"])
    arr = np.zeros((height, width, 3), dtype=np.uint8)
    for y in range(height):
        t = y / max(1, height - 1)
        arr[y, :, :] = _mix_rgb(c2, c1, min(1.0, t * 1.1))
    img = Image.fromarray(arr, mode="RGB")
    draw = ImageDraw.Draw(img)
    draw.rectangle([28, 28, width - 28, height - 28], outline=acc, width=2)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    img.save(out_path, format="PNG")


def resolve_or_generate_scene_visual(
    brief: dict[str, Any],
    reel_identity: dict[str, Any],
    visuals_dir: Path,
    project_id: str,
    allow_cc0_catalog: bool = True,
    simulate_failure_scenes: set[str] | None = None,
) -> dict[str, Any]:
    """Resolve CC0 visual asset or synthesize scene-aware visual with explicit fallback tracking."""
    sid = brief["scene_id"]
    out_backdrop = visuals_dir / f"{sid}_backdrop.png"
    fallback_used = False
    fallback_reason: str | None = None
    source = "procedural_scene_synthesizer"
    license_name = "CC0-1.0 (Generated Local)"
    attribution = "None required"
    matched_cc0 = None

    try:
        if simulate_failure_scenes and sid in simulate_failure_scenes:
            raise RuntimeError(f"Simulated primary visual generation error for {sid}")

        if allow_cc0_catalog:
            matched_cc0 = _find_matching_cc0_asset(brief)
        if matched_cc0 is not None:
            with Image.open(matched_cc0["path"]) as im:
                im.convert("RGB").resize((720, 1280), Image.Resampling.LANCZOS).save(out_backdrop, format="PNG")
            source = str(matched_cc0["source"])
            license_name = str(matched_cc0["license"])
            attribution = str(matched_cc0["attribution"])
        else:
            _render_scene_backdrop_png(brief, reel_identity, out_backdrop)
    except Exception as exc:
        fallback_used = True
        fallback_reason = str(exc)
        source = "safe_style_fallback_generator"
        license_name = "CC0-1.0 (Generated Fallback)"
        logger.warning("Scene %s primary visual failed (%s); generated style-consistent fallback.", sid, exc)
        _render_safe_fallback_png(brief, reel_identity, out_backdrop)

    rel_for_remotion = f"scene_assets/{project_id}/{out_backdrop.name}"
    return {
        "scene_id": sid,
        "backdrop_path": str(out_backdrop),
        "backdrop_rel_path": rel_for_remotion,
        "motif": brief["motif"],
        "visual_kind": brief["visual_kind"],
        "background_signature": brief["background_signature"],
        "prompt": brief["visual_prompt"],
        "negative_prompt": brief["negative_prompt"],
        "source": source,
        "license": license_name,
        "attribution": attribution,
        "fallback_used": fallback_used,
        "fallback_reason": fallback_reason,
    }


def generate_scene_visuals(
    storyboard: dict[str, Any],
    subtitles_info: dict[str, Any],
    out_dir: Path,
    project_id: str,
    allow_cc0_catalog: bool = True,
    simulate_failure_scenes: set[str] | None = None,
) -> dict[str, Any]:
    """Generate scene-aware visual briefs, prompts, assets, and manifest aligned to subtitles & scenes."""
    scenes = storyboard.get("scenes", [])
    cues = subtitles_info.get("cues", [])
    style = str(storyboard.get("style", "CYBER_EXPLAINER"))
    category = str(storyboard.get("category", "Technology and AI"))
    topic = str(storyboard.get("topic", "Explainer"))

    reel_identity = build_reel_visual_identity(project_id, style, category, topic)
    visuals_dir = (out_dir / "visuals").resolve()
    visuals_dir.mkdir(parents=True, exist_ok=True)

    used_motifs: list[str] = []
    scene_records: list[dict[str, Any]] = []
    updated_scenes: list[dict[str, Any]] = []

    for idx, sc in enumerate(scenes):
        matched_cues = match_captions_to_scene(sc, cues)
        brief = build_scene_visual_brief(
            scene=sc,
            matched_captions=matched_cues,
            scene_index=idx,
            total_scenes=len(scenes),
            topic=topic,
            category=category,
            style=style,
            reel_identity=reel_identity,
            used_motifs=used_motifs,
        )
        used_motifs.append(brief["motif"])

        asset_info = resolve_or_generate_scene_visual(
            brief=brief,
            reel_identity=reel_identity,
            visuals_dir=visuals_dir,
            project_id=project_id,
            allow_cc0_catalog=allow_cc0_catalog,
            simulate_failure_scenes=simulate_failure_scenes,
        )

        enriched_scene = {
            **sc,
            "background": brief["background_signature"],
            "visual_brief": brief,
            "visual_asset": asset_info,
        }
        updated_scenes.append(enriched_scene)
        scene_records.append(
            {
                "scene_id": sc["scene_id"],
                "start_sec": sc["start_sec"],
                "end_sec": sc["end_sec"],
                "duration_sec": sc["duration_sec"],
                "narration_text": sc["narration_text"],
                "matched_captions": matched_cues,
                "motif": brief["motif"],
                "visual_kind": brief["visual_kind"],
                "visual_prompt": brief["visual_prompt"],
                "negative_prompt": brief["negative_prompt"],
                "background_signature": brief["background_signature"],
                "asset_path": asset_info["backdrop_path"],
                "backdrop_rel_path": asset_info["backdrop_rel_path"],
                "source": asset_info["source"],
                "license": asset_info["license"],
                "attribution": asset_info["attribution"],
                "fallback_used": asset_info["fallback_used"],
                "fallback_reason": asset_info["fallback_reason"],
            }
        )

    storyboard["reel_visual_identity"] = reel_identity
    storyboard["scenes"] = updated_scenes

    prompts = [r["visual_prompt"] for r in scene_records]
    backgrounds = [r["background_signature"] for r in scene_records]
    visual_manifest = {
        "project_id": project_id,
        "generated_at": dt.datetime.now(dt.timezone.utc).isoformat(),
        "topic": topic,
        "category": category,
        "style": style,
        "reel_visual_identity": reel_identity,
        "scene_count": len(scene_records),
        "unique_prompt_count": len(set(prompts)),
        "unique_background_count": len(set(backgrounds)),
        "fallback_count": sum(1 for r in scene_records if r["fallback_used"]),
        "scenes": scene_records,
    }
    manifest_path = out_dir / f"{project_id}_visual_manifest.json"
    manifest_path.write_text(json.dumps(visual_manifest, indent=2), encoding="utf-8")

    return {
        "ok": True,
        "manifest_path": str(manifest_path),
        "visuals_dir": str(visuals_dir),
        "reel_visual_identity": reel_identity,
        "unique_prompt_count": visual_manifest["unique_prompt_count"],
        "unique_background_count": visual_manifest["unique_background_count"],
        "fallback_count": visual_manifest["fallback_count"],
        "scenes": scene_records,
    }
