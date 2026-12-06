"""Modular local TTS engine with Piper TTS primary + manual upload option."""

from __future__ import annotations

import shutil
import subprocess
import wave
from abc import ABC, abstractmethod
from pathlib import Path
from typing import Any

from app.common import STUDIO_ROOT, ffprobe_inspect, get_logger, load_settings

logger = get_logger("tts")


class BaseTTSProvider(ABC):
    """Modular base interface for local/offline TTS providers."""

    name: str = "base"

    @abstractmethod
    def synthesize(self, text: str, out_wav: Path, speed_scale: float = 1.0) -> dict[str, Any]:
        raise NotImplementedError


class PiperTTSProvider(BaseTTSProvider):
    """Local offline Piper TTS provider using ONNX voice models."""

    name = "piper"

    def __init__(self, model_path: Path):
        self.model_path = model_path

    def is_ready(self) -> tuple[bool, str]:
        if not self.model_path.exists():
            return False, f"Piper voice model not found at {self.model_path}"
        cfg_path = Path(str(self.model_path) + ".json")
        if not cfg_path.exists():
            return False, f"Piper voice config JSON missing at {cfg_path}"
        try:
            import piper  # type: ignore  # noqa: F401
            return True, "piper_python_ready"
        except Exception:
            if shutil.which("piper"):
                return True, "piper_cli_ready"
            return False, "piper-tts package and piper CLI are unavailable"

    def synthesize(self, text: str, out_wav: Path, speed_scale: float = 1.0) -> dict[str, Any]:
        ready, reason = self.is_ready()
        if not ready:
            return {"ok": False, "provider": self.name, "error": reason}

        out_wav.parent.mkdir(parents=True, exist_ok=True)
        length_scale = round(1.0 / max(0.6, min(1.6, speed_scale)), 3)

        # Primary: Python piper.voice API
        try:
            from piper.voice import PiperVoice  # type: ignore

            try:
                from piper.config import SynthesisConfig  # type: ignore

                syn_cfg = SynthesisConfig(length_scale=length_scale)
            except Exception:
                syn_cfg = None

            voice = PiperVoice.load(str(self.model_path))
            with wave.open(str(out_wav), "wb") as wav_file:
                if syn_cfg is not None:
                    voice.synthesize_wav(text, wav_file, syn_config=syn_cfg)
                else:
                    voice.synthesize_wav(text, wav_file)

            probe = ffprobe_inspect(out_wav)
            if probe.get("valid") and probe.get("duration", 0) > 0.3:
                return {
                    "ok": True,
                    "provider": self.name,
                    "voice_model": self.model_path.name,
                    "wav_path": str(out_wav),
                    "duration_sec": probe["duration"],
                }
        except Exception as exc:
            logger.warning("Piper Python API failed (%s); trying CLI fallback if installed.", exc)
            piper_bin = shutil.which("piper")
            if piper_bin:
                proc = subprocess.run(
                    [piper_bin, "--model", str(self.model_path), "--length_scale", str(length_scale), "--output_file", str(out_wav)],
                    input=text,
                    text=True,
                    capture_output=True,
                    timeout=120,
                )
                probe = ffprobe_inspect(out_wav)
                if proc.returncode == 0 and probe.get("valid") and probe.get("duration", 0) > 0.3:
                    return {
                        "ok": True,
                        "provider": self.name,
                        "voice_model": self.model_path.name,
                        "wav_path": str(out_wav),
                        "duration_sec": probe["duration"],
                    }
            return {"ok": False, "provider": self.name, "error": str(exc)}

        return {"ok": False, "provider": self.name, "error": "Piper synthesized empty audio"}


def resolve_voice_model_path(voice_name_or_path: str | None = None) -> Path:
    settings = load_settings()
    tts_cfg = settings.get("tts", {})
    raw = voice_name_or_path or str(tts_cfg.get("model_path", "assets/voices/en_US-lessac-medium.onnx"))
    p = Path(raw)
    if p.suffix != ".onnx":
        p = STUDIO_ROOT / "assets" / "voices" / f"{raw}.onnx"
    elif not p.is_absolute():
        p = STUDIO_ROOT / p
    return p.resolve()


def generate_narration_audio(
    text: str,
    out_wav: Path,
    voice: str | None = None,
    speed_scale: float | None = None,
    manual_voiceover_path: Path | None = None,
) -> dict[str, Any]:
    """Generate voiceover via Piper TTS or validate a user-uploaded manual voiceover."""
    settings = load_settings()
    tts_cfg = settings.get("tts", {})
    spd = float(speed_scale or tts_cfg.get("speed_scale", 1.05))

    if manual_voiceover_path:
        if not manual_voiceover_path.exists():
            return {"ok": False, "provider": "manual_upload", "error": f"Manual voiceover not found: {manual_voiceover_path}"}
        probe = ffprobe_inspect(manual_voiceover_path)
        if not probe.get("valid") or not probe.get("has_audio"):
            return {"ok": False, "provider": "manual_upload", "error": "Uploaded voiceover has no valid audio stream."}
        out_wav.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(manual_voiceover_path, out_wav)
        return {
            "ok": True,
            "provider": "manual_upload",
            "voice_model": manual_voiceover_path.name,
            "wav_path": str(out_wav),
            "duration_sec": probe["duration"],
        }

    out_wav = out_wav.resolve()
    model_path = resolve_voice_model_path(voice)
    provider = PiperTTSProvider(model_path)
    res = provider.synthesize(text=text, out_wav=out_wav, speed_scale=spd)
    if not res.get("ok"):
        res["manual_upload_supported"] = bool(tts_cfg.get("allow_manual_upload", True))
        res["hint"] = (
            "Piper TTS is unavailable or voice model is missing. "
            "Run scripts/download_piper_voice.py or upload a manual voiceover WAV/MP3."
        )
    return res
