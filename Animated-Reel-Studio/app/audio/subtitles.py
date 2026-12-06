"""Subtitle generation synchronized with actual narration audio & storyboard timing."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from app.common import CACHE_DIR, get_logger, load_settings

logger = get_logger("subtitles")


def _fmt_srt_time(sec: float) -> str:
    s = max(0.0, sec)
    h = int(s // 3600)
    m = int((s % 3600) // 60)
    rem = s % 60.0
    ms = int(round((rem - int(rem)) * 1000))
    si = int(rem)
    if ms >= 1000:
        ms = 0
        si += 1
    return f"{h:02d}:{m:02d}:{si:02d},{ms:03d}"


def _chunk_words_into_cues(
    words_with_timing: list[dict[str, Any]],
    max_words: int = 4,
    max_chars: int = 24,
) -> list[dict[str, Any]]:
    cues: list[dict[str, Any]] = []
    cur: list[dict[str, Any]] = []
    cur_len = 0
    for w in words_with_timing:
        wt = w["word"].strip()
        if not wt:
            continue
        add_len = len(wt) + (1 if cur else 0)
        if cur and (len(cur) >= max_words or cur_len + add_len > max_chars):
            cues.append(
                {
                    "start": cur[0]["start"],
                    "end": cur[-1]["end"],
                    "text": " ".join(x["word"] for x in cur),
                    "words": cur,
                }
            )
            cur = [w]
            cur_len = len(wt)
        else:
            cur.append(w)
            cur_len += add_len

        if wt.endswith((".", "!", "?", ",")) and len(cur) >= 2:
            cues.append(
                {
                    "start": cur[0]["start"],
                    "end": cur[-1]["end"],
                    "text": " ".join(x["word"] for x in cur),
                    "words": cur,
                }
            )
            cur = []
            cur_len = 0

    if cur:
        cues.append(
            {
                "start": cur[0]["start"],
                "end": cur[-1]["end"],
                "text": " ".join(x["word"] for x in cur),
                "words": cur,
            }
        )
    return cues


def _try_whisper_word_alignment(audio_path: Path, model_size: str = "tiny") -> list[dict[str, Any]] | None:
    """Optional local faster-whisper alignment when model is available."""
    try:
        from faster_whisper import WhisperModel  # type: ignore

        model = WhisperModel(model_size, device="cpu", compute_type="int8", cpu_threads=2, num_workers=1, local_files_only=True)
        segs, _ = model.transcribe(str(audio_path), beam_size=1, vad_filter=True, word_timestamps=True)
        words: list[dict[str, Any]] = []
        for s in segs:
            for w in getattr(s, "words", []) or []:
                wt = (w.word or "").strip()
                if wt:
                    words.append({"word": wt, "start": round(float(w.start), 3), "end": round(float(w.end), 3)})
        return words if len(words) >= 4 else None
    except Exception as exc:
        logger.info("Whisper fallback alignment unavailable (%s); using scene-proportional TTS timing.", exc)
        return None


def generate_synced_subtitles(
    storyboard: dict[str, Any],
    voice_wav: Path | None,
    out_dir: Path,
    project_id: str,
    use_whisper_fallback: bool = True,
) -> dict[str, Any]:
    """Build synchronized subtitle cues + SRT file from TTS audio or scene narration."""
    settings = load_settings()
    sub_cfg = settings.get("subtitles", {})
    max_words = int(sub_cfg.get("max_words_per_chunk", 4))
    max_chars = int(sub_cfg.get("max_chars_per_line", 24))

    words_timed: list[dict[str, Any]] | None = None
    alignment_mode = "scene_proportional"

    if use_whisper_fallback and sub_cfg.get("whisper_fallback_alignment", True) and voice_wav and voice_wav.exists():
        # Only attempt Whisper if cache already exists or download succeeds cleanly
        if (CACHE_DIR / "huggingface").exists():
            words_timed = _try_whisper_word_alignment(voice_wav, str(sub_cfg.get("whisper_model", "tiny")))
            if words_timed:
                alignment_mode = "whisper_word_timestamps"

    if not words_timed:
        words_timed = []
        for sc in storyboard.get("scenes", []):
            tokens = [t for t in re.split(r"\s+", sc["narration_text"].strip()) if t]
            if not tokens:
                continue
            sc_start = float(sc["start_sec"])
            sc_end = max(sc_start + 0.5, float(sc["end_sec"]) - 0.12)
            # Weight word duration slightly by character length for more natural pacing
            weights = [max(2, len(re.sub(r"[^A-Za-z0-9]", "", tok))) for tok in tokens]
            total_w = sum(weights)
            cursor = sc_start
            span = sc_end - sc_start
            for tok, w in zip(tokens, weights):
                w_dur = span * (w / total_w)
                words_timed.append(
                    {
                        "word": tok,
                        "start": round(cursor, 3),
                        "end": round(cursor + w_dur, 3),
                    }
                )
                cursor += w_dur

    cues = _chunk_words_into_cues(words_timed, max_words=max_words, max_chars=max_chars)

    out_dir.mkdir(parents=True, exist_ok=True)
    srt_path = out_dir / f"{project_id}.srt"
    json_path = out_dir / f"{project_id}_subtitles.json"

    srt_lines = []
    for idx, cue in enumerate(cues, start=1):
        srt_lines.append(f"{idx}\n{_fmt_srt_time(cue['start'])} --> {_fmt_srt_time(cue['end'])}\n{cue['text']}\n")
    srt_path.write_text("\n".join(srt_lines), encoding="utf-8")
    json_path.write_text(json.dumps({"alignment_mode": alignment_mode, "cues": cues}, indent=2), encoding="utf-8")

    return {
        "ok": len(cues) > 0,
        "alignment_mode": alignment_mode,
        "cues": cues,
        "cue_count": len(cues),
        "srt_path": str(srt_path),
        "json_path": str(json_path),
        "safe_margin_bottom_px": int(sub_cfg.get("safe_margin_bottom_px", 290)),
        "safe_margin_horizontal_px": int(sub_cfg.get("safe_margin_horizontal_px", 70)),
    }
