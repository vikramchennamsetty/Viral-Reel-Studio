"""CPU-friendly speech recognition (faster-whisper) with optional Edge TTS narration."""

from __future__ import annotations

import asyncio
import json
import re
import sys
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import (  # noqa: E402
    ffprobe_inspect,
    get_export_dir,
    get_ffmpeg_bin,
    get_logger,
    get_temp_dir,
    load_settings,
    run_cmd,
)

logger = get_logger("transcribe")


def resolve_whisper_runtime(tr_cfg: dict[str, Any]) -> tuple[str, str]:
    """Select CPU/GPU Whisper device and compute_type without requiring CUDA."""
    req_dev = str(tr_cfg.get("device", "auto")).lower()
    req_compute = str(tr_cfg.get("compute_type", "auto")).lower()
    cuda_ok = False
    if req_dev in {"auto", "cuda"}:
        try:
            import ctranslate2  # type: ignore

            cuda_ok = ctranslate2.get_cuda_device_count() > 0
        except Exception:
            try:
                import torch  # type: ignore

                cuda_ok = bool(torch.cuda.is_available())
            except Exception:
                cuda_ok = False

    if req_dev == "cuda" and cuda_ok:
        return "cuda", ("float16" if req_compute == "auto" else req_compute)
    if req_dev == "auto" and cuda_ok:
        return "cuda", ("float16" if req_compute == "auto" else req_compute)
    return "cpu", ("int8" if req_compute in {"auto", "float16"} else req_compute)


def extract_wav_16k(media_path: Path, out_wav: Path) -> bool:
    """Extract mono 16kHz PCM WAV for low-RAM Whisper transcription."""
    out_wav.parent.mkdir(parents=True, exist_ok=True)
    cmd = [
        get_ffmpeg_bin(),
        "-y",
        "-hide_banner",
        "-loglevel",
        "error",
        "-i",
        str(media_path),
        "-vn",
        "-ac",
        "1",
        "-ar",
        "16000",
        "-c:a",
        "pcm_s16le",
        str(out_wav),
    ]
    proc = run_cmd(cmd, timeout=180)
    return proc.returncode == 0 and out_wav.exists() and out_wav.stat().st_size > 1000


def transcribe_media(
    media_path: Path,
    job_id: str,
    force_language: str | None = None,
) -> dict[str, Any]:
    """Transcribe speech with word timestamps using faster-whisper on CPU (int8)."""
    settings = load_settings()
    tr_cfg = settings.get("transcription", {})
    if not tr_cfg.get("enabled", True):
        return {"ok": False, "reason": "transcription_disabled", "segments": [], "text": ""}

    probe = ffprobe_inspect(media_path)
    if not probe.get("has_audio"):
        return {"ok": False, "reason": "no_audio_stream", "segments": [], "text": ""}

    tmp_wav = get_temp_dir() / f"{job_id}_{media_path.stem}_16k.wav"
    if not extract_wav_16k(media_path, tmp_wav):
        return {"ok": False, "reason": "audio_extraction_failed", "segments": [], "text": ""}

    try:
        from faster_whisper import WhisperModel  # type: ignore

        model_size = str(tr_cfg.get("model_size", "tiny"))
        device, compute_type = resolve_whisper_runtime(tr_cfg)
        cpu_threads = int(tr_cfg.get("cpu_threads", 2))
        beam_size = int(tr_cfg.get("beam_size", 2))
        vad_filter = bool(tr_cfg.get("vad_filter", True))
        word_ts = bool(tr_cfg.get("word_timestamps", True))
        lang = force_language or tr_cfg.get("language")

        logger.info("Loading faster-whisper model=%s device=%s compute=%s threads=%d", model_size, device, compute_type, cpu_threads)
        try:
            model = WhisperModel(
                model_size,
                device=device,
                compute_type=compute_type,
                cpu_threads=cpu_threads,
                num_workers=1,
            )
        except Exception as dev_exc:
            if device != "cpu":
                logger.warning("Whisper %s init failed (%s); falling back to CPU int8.", device, dev_exc)
                device, compute_type = "cpu", "int8"
                model = WhisperModel(
                    model_size,
                    device="cpu",
                    compute_type="int8",
                    cpu_threads=cpu_threads,
                    num_workers=1,
                )
            else:
                raise
        raw_segments, info = model.transcribe(
            str(tmp_wav),
            beam_size=beam_size,
            vad_filter=vad_filter,
            word_timestamps=word_ts,
            language=lang,
        )

        segments: list[dict[str, Any]] = []
        full_text_parts: list[str] = []
        for seg in raw_segments:
            words_list = []
            if getattr(seg, "words", None):
                for w in seg.words:
                    w_txt = (w.word or "").strip()
                    if w_txt:
                        words_list.append(
                            {
                                "word": w_txt,
                                "start": round(float(w.start), 3),
                                "end": round(float(w.end), 3),
                                "probability": round(float(getattr(w, "probability", 1.0)), 3),
                            }
                        )
            seg_text = (seg.text or "").strip()
            if seg_text:
                full_text_parts.append(seg_text)
                segments.append(
                    {
                        "start": round(float(seg.start), 3),
                        "end": round(float(seg.end), 3),
                        "text": seg_text,
                        "words": words_list,
                    }
                )

        result = {
            "ok": True,
            "engine": "faster-whisper",
            "model_size": model_size,
            "language": getattr(info, "language", lang or "unknown"),
            "language_probability": round(float(getattr(info, "language_probability", 0.0)), 3),
            "text": " ".join(full_text_parts).strip(),
            "segments": segments,
        }
    except Exception as exc:
        logger.warning("Whisper transcription failed (%s); falling back to empty transcript.", exc)
        result = {
            "ok": False,
            "reason": str(exc),
            "segments": [],
            "text": "",
        }
    finally:
        if tmp_wav.exists():
            tmp_wav.unlink(missing_ok=True)

    out_path = get_export_dir() / "Project_Files" / f"{job_id}_transcript.json"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(result, indent=2), encoding="utf-8")
    return result


def align_script_to_duration(script_text: str, total_duration: float) -> list[dict[str, Any]]:
    """Fallback alignment when script text exists without Whisper speech timestamps."""
    clean = re.sub(r"\s+", " ", script_text).strip()
    if not clean or total_duration <= 0:
        return []
    sentences = [s.strip() for s in re.split(r"(?<=[.!?])\s+", clean) if s.strip()]
    if not sentences:
        sentences = [clean]

    word_counts = [max(1, len(s.split())) for s in sentences]
    total_words = sum(word_counts)
    segments: list[dict[str, Any]] = []
    cursor = 0.2
    usable_dur = max(1.0, total_duration - 0.4)

    for sent, wc in zip(sentences, word_counts):
        seg_dur = usable_dur * (wc / total_words)
        end = min(total_duration, cursor + seg_dur)
        words_raw = sent.split()
        w_dur = (end - cursor) / max(1, len(words_raw))
        words_list = []
        for idx, w in enumerate(words_raw):
            ws = cursor + idx * w_dur
            we = cursor + (idx + 1) * w_dur
            words_list.append({"word": w, "start": round(ws, 3), "end": round(we, 3), "probability": 1.0})
        segments.append(
            {
                "start": round(cursor, 3),
                "end": round(end, 3),
                "text": sent,
                "words": words_list,
            }
        )
        cursor = end
    return segments


async def _edge_tts_async(text: str, out_mp3: Path, voice: str, rate: str, pitch: str) -> None:
    import edge_tts  # type: ignore

    communicate = edge_tts.Communicate(text=text, voice=voice, rate=rate, pitch=pitch)
    await communicate.save(str(out_mp3))


def generate_edge_tts(
    text: str,
    out_audio_path: Path,
    voice: str | None = None,
    rate: str | None = None,
    pitch: str | None = None,
) -> bool:
    """Optional free TTS voiceover synthesis (Edge TTS with gTTS fallback)."""
    settings = load_settings()
    tts_cfg = settings.get("tts", {})
    v = voice or str(tts_cfg.get("voice", "en-US-AndrewNeural"))
    r = rate or str(tts_cfg.get("rate", "+4%"))
    p = pitch or str(tts_cfg.get("pitch", "+0Hz"))

    out_audio_path.parent.mkdir(parents=True, exist_ok=True)
    try:
        asyncio.run(_edge_tts_async(text, out_audio_path, v, r, p))
        if out_audio_path.exists() and out_audio_path.stat().st_size > 1000:
            return True
    except Exception as exc:
        logger.warning("Edge TTS failed (%s); trying gTTS fallback.", exc)

    try:
        from gtts import gTTS  # type: ignore

        tts = gTTS(text=text, lang="en", slow=False)
        tts.save(str(out_audio_path))
        return out_audio_path.exists() and out_audio_path.stat().st_size > 1000
    except Exception as exc2:
        logger.warning("gTTS fallback also failed: %s", exc2)
        return False


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("Usage: transcribe.py <media_file> [job_id]")
        sys.exit(1)
    m_path = Path(sys.argv[1])
    jid = sys.argv[2] if len(sys.argv) > 2 else m_path.stem
    res = transcribe_media(m_path, jid)
    print(json.dumps({"ok": res["ok"], "language": res.get("language"), "segments": len(res.get("segments", []))}, indent=2))
