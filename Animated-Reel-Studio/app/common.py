"""Shared cross-platform paths, settings, logging, and FFmpeg/Browser discovery for Animated-Reel-Studio."""

from __future__ import annotations

import json
import logging
import os
import platform
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

import psutil
import yaml

STUDIO_ROOT = Path(os.environ.get("ARS_STUDIO_ROOT", Path(__file__).resolve().parent.parent)).resolve()
CACHE_DIR = Path(os.environ.get("ARS_CACHE_DIR", str(STUDIO_ROOT / ".cache"))).resolve()
TEMP_DIR = Path(os.environ.get("ARS_TEMP_DIR", str(CACHE_DIR / "tmp"))).resolve()
OUTPUT_DIR = Path(os.environ.get("ARS_OUTPUT_DIR", str(STUDIO_ROOT / "output"))).resolve()
LOGS_DIR = Path(os.environ.get("ARS_LOGS_DIR", str(STUDIO_ROOT / "logs"))).resolve()

CACHE_DIR.mkdir(parents=True, exist_ok=True)
TEMP_DIR.mkdir(parents=True, exist_ok=True)
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
LOGS_DIR.mkdir(parents=True, exist_ok=True)

HF_CACHE_DIR = CACHE_DIR / "huggingface"
HF_CACHE_DIR.mkdir(parents=True, exist_ok=True)
os.environ.setdefault("HF_HOME", str(HF_CACHE_DIR))
os.environ.setdefault("HUGGINGFACE_HUB_CACHE", str(HF_CACHE_DIR / "hub"))


def get_logger(name: str) -> logging.Logger:
    logger = logging.getLogger(f"ars.{name}")
    if logger.handlers:
        return logger
    logger.setLevel(logging.INFO)
    fmt = logging.Formatter("%(asctime)s [%(levelname)s] %(name)s: %(message)s")
    fh = logging.FileHandler(LOGS_DIR / "animated_studio.log", encoding="utf-8")
    fh.setFormatter(fmt)
    sh = logging.StreamHandler(sys.stdout)
    sh.setFormatter(fmt)
    logger.addHandler(fh)
    logger.addHandler(sh)
    return logger


def load_yaml(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    return data if isinstance(data, dict) else {}


def load_settings() -> dict[str, Any]:
    cfg = load_yaml(STUDIO_ROOT / "config" / "settings.yaml")
    if os.environ.get("ARS_OLLAMA_MODEL"):
        cfg.setdefault("planner", {})["ollama_model"] = os.environ["ARS_OLLAMA_MODEL"]
    if os.environ.get("OLLAMA_HOST"):
        cfg.setdefault("planner", {})["ollama_host"] = os.environ["OLLAMA_HOST"]
    if os.environ.get("ARS_PIPER_MODEL"):
        cfg.setdefault("tts", {})["model_path"] = os.environ["ARS_PIPER_MODEL"]
    if os.environ.get("ARS_TTS_SPEED"):
        cfg.setdefault("tts", {})["speed_scale"] = float(os.environ["ARS_TTS_SPEED"])
    if os.environ.get("ARS_REMOTION_CONCURRENCY"):
        cfg.setdefault("remotion", {})["concurrency"] = int(os.environ["ARS_REMOTION_CONCURRENCY"])
    if os.environ.get("ARS_REMOTION_GL"):
        cfg.setdefault("remotion", {})["gl"] = os.environ["ARS_REMOTION_GL"]
    if os.environ.get("ARS_VIDEO_CRF"):
        cfg.setdefault("video", {})["crf"] = int(os.environ["ARS_VIDEO_CRF"])
    return cfg


def load_styles() -> dict[str, Any]:
    return load_yaml(STUDIO_ROOT / "config" / "styles.yaml")


def get_ffmpeg_bin() -> str:
    env_bin = os.environ.get("ARS_FFMPEG_BIN")
    if env_bin and Path(env_bin).exists():
        return env_bin
    found = shutil.which("ffmpeg")
    if not found:
        raise FileNotFoundError("ffmpeg executable not found on PATH or ARS_FFMPEG_BIN.")
    return found


def get_ffprobe_bin() -> str:
    env_bin = os.environ.get("ARS_FFPROBE_BIN")
    if env_bin and Path(env_bin).exists():
        return env_bin
    found = shutil.which("ffprobe")
    if not found:
        raise FileNotFoundError("ffprobe executable not found on PATH or ARS_FFPROBE_BIN.")
    return found


def find_browser_executable() -> str | None:
    """Locate Chrome/Chromium/Edge on Windows or Linux/Colab for Remotion headless rendering."""
    env_b = os.environ.get("ARS_BROWSER_EXECUTABLE")
    if env_b and Path(env_b).exists():
        return env_b

    candidates = [
        shutil.which("google-chrome"),
        shutil.which("chromium"),
        shutil.which("chromium-browser"),
        shutil.which("chrome"),
        shutil.which("msedge"),
    ]
    if platform.system().lower() == "windows":
        candidates.extend(
            [
                r"C:\Program Files\Google\Chrome\Application\chrome.exe",
                r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
                r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
                r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
            ]
        )
    else:
        candidates.extend(
            [
                "/usr/bin/google-chrome",
                "/usr/bin/chromium",
                "/usr/bin/chromium-browser",
            ]
        )
    for cand in candidates:
        if cand and Path(cand).exists():
            return str(Path(cand))
    return None


def resolve_remotion_gl(configured_gl: str = "auto") -> str:
    if configured_gl != "auto":
        return configured_gl
    # SwiftShader works deterministically across headless Windows & Linux/Colab CPU environments
    return "swiftshader"


def check_system_resources() -> dict[str, Any]:
    vm = psutil.virtual_memory()
    disk = shutil.disk_usage(TEMP_DIR)
    return {
        "os": platform.platform(),
        "python": platform.python_version(),
        "cpu_cores": os.cpu_count() or 2,
        "ram_total_gb": round(vm.total / (1024**3), 2),
        "ram_available_gb": round(vm.available / (1024**3), 2),
        "disk_free_gb": round(disk.free / (1024**3), 2),
        "ffmpeg": shutil.which("ffmpeg"),
        "ffprobe": shutil.which("ffprobe"),
        "node": shutil.which("node"),
        "npm": shutil.which("npm"),
        "browser": find_browser_executable(),
    }


def run_cmd(cmd: list[str], cwd: Path | None = None, timeout: int = 600) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        cmd,
        cwd=str(cwd or STUDIO_ROOT),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=timeout,
    )


def ffprobe_inspect(media_path: Path) -> dict[str, Any]:
    resolved = Path(media_path).resolve()
    try:
        ffprobe = get_ffprobe_bin()
    except FileNotFoundError as exc:
        return {"path": str(resolved), "valid": False, "error": str(exc)}

    proc = run_cmd(
        [ffprobe, "-v", "quiet", "-print_format", "json", "-show_format", "-show_streams", str(resolved)],
        timeout=60,
    )
    if proc.returncode != 0:
        return {"path": str(media_path), "valid": False, "error": proc.stderr.strip()}
    try:
        raw = json.loads(proc.stdout)
    except json.JSONDecodeError as exc:
        return {"path": str(media_path), "valid": False, "error": str(exc)}

    streams = raw.get("streams", [])
    fmt = raw.get("format", {})
    v_stream = next((s for s in streams if s.get("codec_type") == "video"), None)
    a_stream = next((s for s in streams if s.get("codec_type") == "audio"), None)

    fps = 0.0
    if v_stream:
        rate_str = v_stream.get("avg_frame_rate") or v_stream.get("r_frame_rate") or "0/1"
        if "/" in rate_str:
            n, d = rate_str.split("/", 1)
            if float(d) > 0:
                fps = round(float(n) / float(d), 3)
        else:
            fps = float(rate_str)

    duration = float(fmt.get("duration") or (v_stream.get("duration") if v_stream else 0) or (a_stream.get("duration") if a_stream else 0) or 0.0)
    return {
        "path": str(media_path),
        "valid": True,
        "format": fmt.get("format_name", ""),
        "size_bytes": int(fmt.get("size", 0) or media_path.stat().st_size),
        "duration": round(duration, 3),
        "has_video": v_stream is not None,
        "width": int(v_stream["width"]) if v_stream and "width" in v_stream else 0,
        "height": int(v_stream["height"]) if v_stream and "height" in v_stream else 0,
        "fps": fps,
        "video_codec": v_stream.get("codec_name", "") if v_stream else "",
        "has_audio": a_stream is not None,
        "audio_codec": a_stream.get("codec_name", "") if a_stream else "",
        "audio_sample_rate": int(a_stream["sample_rate"]) if a_stream and "sample_rate" in a_stream else 0,
    }
