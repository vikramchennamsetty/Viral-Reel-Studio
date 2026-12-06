"""Generate synchronized ASS (styled/animated) and SRT captions from transcripts."""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import get_export_dir, get_logger, load_settings, resolve_caption_font_name  # noqa: E402

logger = get_logger("generate_captions")

STOPWORDS = {
    "the", "a", "an", "and", "or", "but", "in", "on", "at", "to", "for", "of",
    "is", "are", "was", "were", "be", "been", "it", "this", "that", "with", "as",
    "by", "from", "you", "your", "i", "we", "they", "he", "she", "do", "does",
}


def _fmt_ass_time(seconds: float) -> str:
    s = max(0.0, seconds)
    hrs = int(s // 3600)
    mins = int((s % 3600) // 60)
    secs = s % 60.0
    cs = int(round((secs - int(secs)) * 100))
    sec_i = int(secs)
    if cs >= 100:
        cs = 0
        sec_i += 1
    return f"{hrs}:{mins:02d}:{sec_i:02d}.{cs:02d}"


def _fmt_srt_time(seconds: float) -> str:
    s = max(0.0, seconds)
    hrs = int(s // 3600)
    mins = int((s % 3600) // 60)
    secs = s % 60.0
    ms = int(round((secs - int(secs)) * 1000))
    sec_i = int(secs)
    if ms >= 1000:
        ms = 0
        sec_i += 1
    return f"{hrs:02d}:{mins:02d}:{sec_i:02d},{ms:03d}"


def _escape_ass(text: str) -> str:
    return text.replace("\\", "\\\\").replace("{", "\\{").replace("}", "\\}")


def _remap_time_through_clips(orig_t: float, clips: list[dict[str, Any]]) -> float | None:
    """Map source timestamp to edited timeline timestamp if within selected clip spans."""
    if not clips:
        return orig_t
    timeline_offset = 0.0
    for c in clips:
        cs, ce = float(c["start"]), float(c["end"])
        if cs - 0.05 <= orig_t <= ce + 0.05:
            clamped = min(ce, max(cs, orig_t))
            return round(timeline_offset + (clamped - cs), 3)
        timeline_offset += float(c["duration"])
    return None


def _chunk_words(words: list[dict[str, Any]], max_words: int = 4, max_chars: int = 24) -> list[list[dict[str, Any]]]:
    chunks: list[list[dict[str, Any]]] = []
    cur: list[dict[str, Any]] = []
    cur_len = 0
    for w in words:
        wt = w["word"].strip()
        if not wt:
            continue
        add_len = len(wt) + (1 if cur else 0)
        if cur and (len(cur) >= max_words or cur_len + add_len > max_chars):
            chunks.append(cur)
            cur = [w]
            cur_len = len(wt)
        else:
            cur.append(w)
            cur_len += add_len
        if wt.endswith((".", "!", "?", ",")) and len(cur) >= 2:
            chunks.append(cur)
            cur = []
            cur_len = 0
    if cur:
        chunks.append(cur)
    return chunks


def _is_keyword(word: str) -> bool:
    clean = re.sub(r"[^a-zA-Z0-9]", "", word).lower()
    return len(clean) >= 4 and clean not in STOPWORDS


def build_captions(
    job_id: str,
    transcript_segments: list[dict[str, Any]],
    edit_plan: dict[str, Any],
    style_profile: dict[str, Any],
) -> dict[str, Any]:
    """Generate ASS + SRT subtitle files aligned to edited timeline."""
    settings = load_settings()
    cap_cfg = settings.get("captions", {})
    if not cap_cfg.get("enabled", True) or style_profile.get("captions_enabled") is False:
        return {"enabled": False, "ass_path": None, "srt_path": None, "event_count": 0}

    cap_style = style_profile.get("caption_style", {})
    font_name = resolve_caption_font_name(str(cap_style.get("font_name", "Segoe UI")))
    font_size = int(cap_style.get("font_size", 60))
    primary_color = str(cap_style.get("primary_color", "&H00FFFFFF"))
    highlight_color = str(cap_style.get("highlight_color", "&H0000D7FF"))
    outline_color = str(cap_style.get("outline_color", "&H00000000"))
    back_color = str(cap_style.get("back_color", "&H80000000"))
    outline = float(cap_style.get("outline", 3.5))
    shadow = float(cap_style.get("shadow", 1.5))
    alignment = int(cap_style.get("alignment", 2))
    margin_v = max(int(cap_cfg.get("safe_margin_bottom", 260)), int(cap_style.get("margin_v", 310)))
    margin_l = int(cap_cfg.get("safe_margin_left", 70))
    margin_r = int(cap_cfg.get("safe_margin_right", 70))
    word_highlight = bool(cap_style.get("word_highlight", True))
    animation = str(cap_style.get("animation", "pop"))
    max_words = int(cap_cfg.get("max_words_per_line", 4))
    max_chars = int(cap_cfg.get("max_chars_per_line", 26))

    clips = edit_plan.get("clips", [])
    use_external_audio = bool(edit_plan.get("primary_audio_path"))
    total_dur = float(edit_plan.get("target_duration", 30.0))

    # Collect mapped words or sentence segments
    mapped_words: list[dict[str, Any]] = []
    mapped_sentences: list[dict[str, Any]] = []

    for seg in transcript_segments:
        if seg.get("words") and word_highlight:
            for w in seg["words"]:
                if use_external_audio:
                    ms, me = float(w["start"]), float(w["end"])
                else:
                    ms = _remap_time_through_clips(float(w["start"]), clips)
                    me = _remap_time_through_clips(float(w["end"]), clips)
                if ms is not None and me is not None and ms < total_dur and me > ms:
                    mapped_words.append(
                        {"word": w["word"], "start": ms, "end": min(total_dur, me)}
                    )
        else:
            if use_external_audio:
                ms, me = float(seg["start"]), float(seg["end"])
            else:
                ms = _remap_time_through_clips(float(seg["start"]), clips)
                me = _remap_time_through_clips(float(seg["end"]), clips)
            if ms is not None and me is not None and ms < total_dur and me > ms:
                mapped_sentences.append({"text": seg["text"], "start": ms, "end": min(total_dur, me)})

    ass_header = f"""[Script Info]
Title: {job_id}
ScriptType: v4.00+
PlayResX: 1080
PlayResY: 1920
WrapStyle: 2
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Default,{font_name},{font_size},{primary_color},{highlight_color},{outline_color},{back_color},-1,0,0,0,100,100,0,0,1,{outline},{shadow},{alignment},{margin_l},{margin_r},{margin_v},1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""

    ass_events: list[str] = []
    srt_entries: list[str] = []
    srt_idx = 1

    if mapped_words:
        chunks = _chunk_words(mapped_words, max_words=max_words, max_chars=max_chars)
        for chunk in chunks:
            chunk_start = chunk[0]["start"]
            chunk_end = max(chunk[-1]["end"], chunk_start + 0.25)
            plain_line = " ".join(w["word"].strip() for w in chunk)

            srt_entries.append(
                f"{srt_idx}\n{_fmt_srt_time(chunk_start)} --> {_fmt_srt_time(chunk_end)}\n{plain_line}\n"
            )
            srt_idx += 1

            # Emit per-word active highlight slices inside chunk
            for active_i, w_active in enumerate(chunk):
                s_t = w_active["start"]
                e_t = chunk[active_i + 1]["start"] if active_i + 1 < len(chunk) else chunk_end
                if e_t <= s_t:
                    e_t = s_t + 0.12

                styled_tokens: list[str] = []
                for j, tok in enumerate(chunk):
                    txt = _escape_ass(tok["word"].strip())
                    if j == active_i:
                        styled_tokens.append(f"{{\\c{highlight_color}\\fscx108\\fscy108}}{txt}{{\\rDefault}}")
                    elif _is_keyword(tok["word"]):
                        styled_tokens.append(f"{{\\b1}}{txt}{{\\rDefault}}")
                    else:
                        styled_tokens.append(txt)

                anim_tag = "{\\fad(70,50)}" if animation == "fade" else "{\\fscx96\\fscy96\\t(0,70,\\fscx100\\fscy100)}"
                line_text = anim_tag + " ".join(styled_tokens)
                ass_events.append(
                    f"Dialogue: 0,{_fmt_ass_time(s_t)},{_fmt_ass_time(e_t)},Default,,0,0,0,,{line_text}"
                )
    else:
        # Sentence-based fallback
        for seg in mapped_sentences:
            s_t = seg["start"]
            e_t = max(seg["end"], s_t + 0.4)
            words = seg["text"].split()
            styled_tokens = []
            for tok in words:
                esc = _escape_ass(tok)
                if _is_keyword(tok):
                    styled_tokens.append(f"{{\\c{highlight_color}}}{esc}{{\\rDefault}}")
                else:
                    styled_tokens.append(esc)
            anim_tag = "{\\fad(120,100)}"
            ass_events.append(
                f"Dialogue: 0,{_fmt_ass_time(s_t)},{_fmt_ass_time(e_t)},Default,,0,0,0,,{anim_tag}{' '.join(styled_tokens)}"
            )
            srt_entries.append(
                f"{srt_idx}\n{_fmt_srt_time(s_t)} --> {_fmt_srt_time(e_t)}\n{seg['text']}\n"
            )
            srt_idx += 1

    cap_dir = get_export_dir() / "Captions"
    cap_dir.mkdir(parents=True, exist_ok=True)
    ass_path = cap_dir / f"{job_id}.ass"
    srt_path = cap_dir / f"{job_id}.srt"
    ass_path.write_text(ass_header + "\n".join(ass_events) + "\n", encoding="utf-8")
    srt_path.write_text("\n".join(srt_entries), encoding="utf-8")

    logger.info("Captions generated: %s (%d ASS events, %d SRT lines)", ass_path.name, len(ass_events), srt_idx - 1)
    return {
        "enabled": len(ass_events) > 0,
        "ass_path": str(ass_path),
        "srt_path": str(srt_path),
        "event_count": len(ass_events),
        "margin_v": margin_v,
        "margin_l": margin_l,
        "margin_r": margin_r,
    }
