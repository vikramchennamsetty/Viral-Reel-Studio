"""Shared configuration, logging, resource checks, and cross-platform FFmpeg/FFprobe helpers."""

from __future__ import annotations

import json
import logging
import os
import platform
import re
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

import psutil
import yaml

STUDIO_ROOT = Path(os.environ.get("VRS_STUDIO_ROOT", Path(__file__).resolve().parent.parent)).resolve()
DATA_ROOT = Path(os.environ.get("VRS_DATA_DIR", str(STUDIO_ROOT))).resolve()
CACHE_DIR = Path(os.environ.get("VRS_CACHE_DIR", str(STUDIO_ROOT / ".cache"))).resolve()
TEMP_DIR = Path(os.environ.get("VRS_TEMP_DIR", str(CACHE_DIR))).resolve()
HF_CACHE_DIR = CACHE_DIR / "huggingface"

# Keep model caches in configurable CACHE_DIR (defaults to project .cache on D: locally or /content in Colab)
CACHE_DIR.mkdir(parents=True, exist_ok=True)
TEMP_DIR.mkdir(parents=True, exist_ok=True)
HF_CACHE_DIR.mkdir(parents=True, exist_ok=True)
os.environ.setdefault("HF_HOME", str(HF_CACHE_DIR))
os.environ.setdefault("HUGGINGFACE_HUB_CACHE", str(HF_CACHE_DIR / "hub"))
os.environ.setdefault("TORCH_HOME", str(CACHE_DIR / "torch"))

VIDEO_EXTS = {".mp4", ".mov", ".mkv", ".avi", ".webm", ".m4v"}
AUDIO_EXTS = {".mp3", ".wav", ".aac", ".m4a", ".flac", ".ogg"}
IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".webp", ".bmp"}
TEXT_EXTS = {".txt", ".md", ".json", ".yaml", ".yml"}

_LINUX_FONT_CANDIDATES = [
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
    "/usr/share/fonts/truetype/freefont/FreeSansBold.ttf",
    "/usr/share/fonts/truetype/noto/NotoSans-Bold.ttf",
]

_WINDOWS_FONT_CANDIDATES = [
    "C:/Windows/Fonts/segoeuib.ttf",
    "C:/Windows/Fonts/arialbd.ttf",
    "C:/Windows/Fonts/calibrib.ttf",
]

_LINUX_FONT_FAMILY_MAP = {
    "segoe ui": "DejaVu Sans",
    "impact": "DejaVu Sans",
    "georgia": "DejaVu Serif",
    "arial": "Liberation Sans",
    "calibri": "DejaVu Sans",
}


def get_raw_dir() -> Path:
    return Path(os.environ.get("VRS_RAW_DIR", str(DATA_ROOT / "Raw_Footage"))).resolve()


def get_export_dir() -> Path:
    return Path(os.environ.get("VRS_EXPORT_DIR", str(DATA_ROOT / "Export"))).resolve()


def get_style_ref_dir() -> Path:
    return Path(os.environ.get("VRS_STYLE_REF_DIR", str(DATA_ROOT / "Style_Reference"))).resolve()


def get_assets_dir() -> Path:
    return Path(os.environ.get("VRS_ASSETS_DIR", str(STUDIO_ROOT / "Assets"))).resolve()


def get_logs_dir() -> Path:
    return Path(os.environ.get("VRS_LOGS_DIR", str(DATA_ROOT / "logs"))).resolve()


def get_temp_dir() -> Path:
    d = Path(os.environ.get("VRS_TEMP_DIR", str(TEMP_DIR))).resolve()
    d.mkdir(parents=True, exist_ok=True)
    return d


def get_ffmpeg_bin() -> str:
    env_bin = os.environ.get("VRS_FFMPEG_BIN")
    if env_bin and Path(env_bin).exists():
        return env_bin
    found = shutil.which("ffmpeg")
    if not found:
        raise FileNotFoundError("ffmpeg executable not found on PATH or VRS_FFMPEG_BIN.")
    return found


def get_ffprobe_bin() -> str:
    env_bin = os.environ.get("VRS_FFPROBE_BIN")
    if env_bin and Path(env_bin).exists():
        return env_bin
    found = shutil.which("ffprobe")
    if not found:
        raise FileNotFoundError("ffprobe executable not found on PATH or VRS_FFPROBE_BIN.")
    return found


def resolve_font_path(configured_font_file: str | None = None) -> Path | None:
    """Resolve an existing TTF/OTF font across Assets/Fonts, Windows, and Linux/Colab."""
    candidates: list[Path] = []
    if configured_font_file:
        candidates.append(Path(configured_font_file))

    assets_fonts = get_assets_dir() / "Fonts"
    if assets_fonts.exists():
        for ext in ("*.ttf", "*.otf"):
            candidates.extend(sorted(assets_fonts.glob(ext)))

    if platform.system().lower() == "windows":
        candidates.extend(Path(p) for p in _WINDOWS_FONT_CANDIDATES)
    else:
        candidates.extend(Path(p) for p in _LINUX_FONT_CANDIDATES)

    for cand in candidates:
        try:
            if cand.exists() and cand.is_file():
                return cand
        except OSError:
            continue
    return None


def resolve_caption_font_name(configured_font_name: str) -> str:
    """Map Windows-only font family names to Linux equivalents when running on Linux/Colab."""
    if platform.system().lower() == "windows":
        return configured_font_name
    mapped = _LINUX_FONT_FAMILY_MAP.get(configured_font_name.strip().lower())
    return mapped or configured_font_name


def get_logger(name: str) -> logging.Logger:
    """Create or retrieve a logger writing to logs/studio.log and stdout."""
    logger = logging.getLogger(name)
    if logger.handlers:
        return logger

    logger.setLevel(logging.INFO)
    log_dir = get_logs_dir()
    log_dir.mkdir(parents=True, exist_ok=True)
    fmt = logging.Formatter("%(asctime)s [%(levelname)s] %(name)s: %(message)s")

    file_handler = logging.FileHandler(log_dir / "studio.log", encoding="utf-8")
    file_handler.setFormatter(fmt)
    stream_handler = logging.StreamHandler(sys.stdout)
    stream_handler.setFormatter(fmt)

    logger.addHandler(file_handler)
    logger.addHandler(stream_handler)
    return logger


def load_yaml(path: Path) -> dict[str, Any]:
    """Load a YAML file safely, returning an empty dict if missing."""
    if not path.exists():
        return {}
    with path.open("r", encoding="utf-8") as fh:
        data = yaml.safe_load(fh)
    return data if isinstance(data, dict) else {}


def load_settings() -> dict[str, Any]:
    """Load Config/settings.yaml and apply optional VRS_* environment overrides."""
    cfg = load_yaml(STUDIO_ROOT / "Config" / "settings.yaml")
    if os.environ.get("VRS_FFMPEG_THREADS"):
        cfg.setdefault("system", {})["ffmpeg_threads"] = int(os.environ["VRS_FFMPEG_THREADS"])
    if os.environ.get("VRS_VIDEO_PRESET"):
        cfg.setdefault("output", {})["video_preset"] = os.environ["VRS_VIDEO_PRESET"]
    if os.environ.get("VRS_WHISPER_MODEL"):
        cfg.setdefault("transcription", {})["model_size"] = os.environ["VRS_WHISPER_MODEL"]
    if os.environ.get("VRS_WHISPER_DEVICE"):
        cfg.setdefault("transcription", {})["device"] = os.environ["VRS_WHISPER_DEVICE"]
    return cfg


def load_presets() -> dict[str, Any]:
    return load_yaml(STUDIO_ROOT / "Config" / "presets.yaml")


def load_audio_config() -> dict[str, Any]:
    return load_yaml(STUDIO_ROOT / "Config" / "audio_config.yaml")


def _extract_yaml_block(md_path: Path) -> dict[str, Any]:
    """Extract the first fenced ```yaml ... ``` block from a Markdown file."""
    if not md_path.exists():
        return {}
    text = md_path.read_text(encoding="utf-8")
    match = re.search(r"```yaml\s*\n(.*?)```", text, flags=re.DOTALL)
    if not match:
        return {}
    parsed = yaml.safe_load(match.group(1))
    return parsed if isinstance(parsed, dict) else {}


def deep_merge(base: dict[str, Any], override: dict[str, Any]) -> dict[str, Any]:
    """Recursively merge override dict into a copy of base dict."""
    result = dict(base)
    for k, v in override.items():
        if isinstance(v, dict) and isinstance(result.get(k), dict):
            result[k] = deep_merge(result[k], v)
        elif v is not None:
            result[k] = v
    return result


def resolve_style_profile(preset_name: str | None = None) -> dict[str, Any]:
    """Resolve active style profile: presets.yaml <- Style_Reference/STYLE.md <- STYLE.md."""
    presets_data = load_presets()
    all_presets = presets_data.get("presets", {})
    default_name = presets_data.get("default_preset", "CINEMATIC")

    # Allow DATA_ROOT/STYLE.md override (e.g. Drive-synced STYLE.md in Colab) or repo STYLE.md
    data_style_path = DATA_ROOT / "STYLE.md"
    root_style_path = data_style_path if data_style_path.exists() else (STUDIO_ROOT / "STYLE.md")
    root_style = _extract_yaml_block(root_style_path).get("style_profile", {})
    ref_style = _extract_yaml_block(get_style_ref_dir() / "STYLE.md").get(
        "reference_analysis", {}
    )

    chosen_preset = preset_name
    if not chosen_preset:
        if root_style.get("override_preset") and root_style.get("base_preset"):
            chosen_preset = root_style["base_preset"]
        elif ref_style.get("derived_preset") and ref_style.get("status") != "no_references_using_default":
            chosen_preset = ref_style["derived_preset"]
        else:
            chosen_preset = default_name

    base_profile = dict(all_presets.get(chosen_preset, all_presets.get(default_name, {})))
    base_profile["preset_name"] = chosen_preset

    if not preset_name and ref_style.get("status") == "analyzed":
        ref_metrics = ref_style.get("metrics", {})
        if ref_metrics.get("avg_shot_duration_sec"):
            base_profile["avg_shot_duration_sec"] = float(ref_metrics["avg_shot_duration_sec"])
        if "letterbox_detected" in ref_metrics:
            base_profile["letterbox"] = bool(ref_metrics["letterbox_detected"])

    if root_style.get("override_preset", False) and (
        not preset_name or preset_name == root_style.get("base_preset")
    ):
        pacing = root_style.get("pacing", {})
        hook = root_style.get("hook", {})
        motion = root_style.get("motion", {})
        captions = root_style.get("captions", {})
        color = root_style.get("color_grading", {})
        audio = root_style.get("audio", {})

        mapped_override: dict[str, Any] = {}
        for k in ("avg_shot_duration_sec", "min_shot_duration_sec", "max_shot_duration_sec", "target_duration_sec"):
            if k in pacing:
                mapped_override[k] = pacing[k]
        if "style" in hook:
            mapped_override["hook_style"] = hook["style"]
        if "hook_duration_sec" in hook:
            mapped_override["hook_duration_sec"] = hook["hook_duration_sec"]
        if "title_overlay" in hook:
            mapped_override["hook_title_overlay"] = hook["title_overlay"]
        for k in ("zoom_intensity", "punch_in_probability", "transition_type", "transition_duration_sec"):
            if k in motion:
                mapped_override[k] = motion[k]
        if captions:
            mapped_override["caption_style"] = {
                k: v for k, v in captions.items() if k not in ("enabled", "position")
            }
            if "enabled" in captions:
                mapped_override["captions_enabled"] = captions["enabled"]
        if color:
            if "letterbox" in color:
                mapped_override["letterbox"] = color["letterbox"]
            mapped_override["color_grade"] = {
                k: v for k, v in color.items() if k != "letterbox"
            }
        if audio:
            mapped_override["audio"] = {
                "music_intensity": audio.get("music_intensity", 0.22),
                "sfx_enabled": audio.get("sfx_enabled", True),
                "duck_music": audio.get("duck_music_under_dialogue", True),
            }
        base_profile = deep_merge(base_profile, mapped_override)

    return base_profile


def check_system_resources() -> dict[str, Any]:
    """Return current RAM, CPU, and disk metrics."""
    vm = psutil.virtual_memory()
    disk = shutil.disk_usage(get_temp_dir())
    return {
        "os": platform.system(),
        "ram_total_gb": round(vm.total / (1024**3), 2),
        "ram_available_gb": round(vm.available / (1024**3), 2),
        "ram_available_mb": round(vm.available / (1024**2), 1),
        "cpu_cores": os.cpu_count() or 2,
        "disk_free_gb": round(disk.free / (1024**3), 2),
        "ffmpeg_path": shutil.which("ffmpeg"),
        "ffprobe_path": shutil.which("ffprobe"),
    }


def run_cmd(
    cmd: list[str],
    cwd: Path | None = None,
    timeout: int = 600,
) -> subprocess.CompletedProcess[str]:
    """Run a command with UTF-8 output capture."""
    proc = subprocess.run(
        cmd,
        cwd=str(cwd or DATA_ROOT),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=timeout,
    )
    return proc


def ffprobe_inspect(media_path: Path) -> dict[str, Any]:
    """Inspect a video/audio/image file using FFprobe."""
    try:
        ffprobe = get_ffprobe_bin()
    except FileNotFoundError as exc:
        return {"path": str(media_path), "valid": False, "error": str(exc)}

    cmd = [
        ffprobe,
        "-v",
        "quiet",
        "-print_format",
        "json",
        "-show_format",
        "-show_streams",
        str(media_path),
    ]
    proc = run_cmd(cmd, timeout=60)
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
            num, den = rate_str.split("/", 1)
            if float(den) > 0:
                fps = round(float(num) / float(den), 3)
        else:
            fps = float(rate_str)

    duration = 0.0
    if fmt.get("duration"):
        duration = float(fmt["duration"])
    elif v_stream and v_stream.get("duration"):
        duration = float(v_stream["duration"])

    return {
        "path": str(media_path),
        "name": media_path.name,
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
        "audio_channels": int(a_stream["channels"]) if a_stream and "channels" in a_stream else 0,
    }


def list_media_files(folder: Path, allowed_exts: set[str]) -> list[Path]:
    """List sorted non-hidden files matching allowed extensions."""
    if not folder.exists():
        return []
    return [
        p
        for p in sorted(folder.iterdir())
        if p.is_file() and not p.name.startswith(".") and p.suffix.lower() in allowed_exts
    ]


def scan_raw_footage(raw_root: Path | None = None) -> dict[str, list[Path]]:
    """Discover all inputs inside Raw_Footage subdirectories (or flat INBOX fallback)."""
    raw = (raw_root or get_raw_dir()).resolve()
    videos = list_media_files(raw / "Videos", VIDEO_EXTS) + list_media_files(raw, VIDEO_EXTS)
    audio = list_media_files(raw / "Audio", AUDIO_EXTS) + list_media_files(raw, AUDIO_EXTS)
    images = list_media_files(raw / "Images", IMAGE_EXTS) + list_media_files(raw, IMAGE_EXTS)
    scripts = list_media_files(raw / "Scripts", TEXT_EXTS)
    topics = list_media_files(raw / "Topics", TEXT_EXTS)
    return {
        "videos": videos,
        "audio": audio,
        "images": images,
        "scripts": scripts,
        "topics": topics,
    }


def to_ffmpeg_rel_path(path: Path, base_dir: Path | None = None) -> str:
    """Convert path to FFmpeg-filter-safe string (relative to base_dir when possible)."""
    anchor = (base_dir or DATA_ROOT).resolve()
    resolved = path.resolve()
    try:
        rel = resolved.relative_to(anchor)
        return rel.as_posix()
    except ValueError:
        return resolved.as_posix().replace(":", "\\:")


def parse_fps_choice(source_fps: float, settings: dict[str, Any]) -> int:
    """Preserve source FPS if within 24-60 FPS and enabled, else return default 30."""
    out_cfg = settings.get("output", {})
    default_fps = int(out_cfg.get("fps", 30))
    if out_cfg.get("preserve_source_fps_when_valid", True) and 23.5 <= source_fps <= 60.5:
        if abs(source_fps - 24.0) < 0.2:
            return 24
        if abs(source_fps - 25.0) < 0.2:
            return 25
        if abs(source_fps - 30.0) < 0.2 or abs(source_fps - 29.97) < 0.2:
            return 30
        if abs(source_fps - 60.0) < 0.2 or abs(source_fps - 59.94) < 0.2:
            return 60
        return int(round(source_fps))
    return default_fps
