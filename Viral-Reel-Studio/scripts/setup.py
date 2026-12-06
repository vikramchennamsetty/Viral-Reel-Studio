"""Environment inspection and dependency verification for Viral-Reel-Studio (Windows & Linux/Colab)."""

from __future__ import annotations

import importlib
import json
import platform
import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import (  # noqa: E402
    DATA_ROOT,
    STUDIO_ROOT,
    check_system_resources,
    get_export_dir,
    get_ffmpeg_bin,
    get_ffprobe_bin,
    get_logger,
    get_temp_dir,
    resolve_font_path,
    run_cmd,
)

logger = get_logger("setup")

REQUIRED_DATA_DIRS = [
    "Raw_Footage/Videos",
    "Raw_Footage/Audio",
    "Raw_Footage/Images",
    "Raw_Footage/Scripts",
    "Raw_Footage/Topics",
    "Style_Reference/Reference_Videos",
    "Style_Reference/Reference_Images",
    "Export/Final",
    "Export/Preview",
    "Export/Captions",
    "Export/Project_Files",
    "logs",
]

REQUIRED_MODULES = [
    ("cv2", "opencv-python-headless"),
    ("PIL", "Pillow"),
    ("numpy", "numpy"),
    ("scipy", "scipy"),
    ("faster_whisper", "faster-whisper"),
    ("yaml", "PyYAML"),
    ("psutil", "psutil"),
    ("pydantic", "pydantic"),
]

OPTIONAL_MODULES = [
    ("edge_tts", "edge-tts"),
    ("gtts", "gTTS"),
    ("rich", "rich"),
    ("torch", "torch"),
]


def ensure_directories() -> None:
    for rel in REQUIRED_DATA_DIRS:
        (DATA_ROOT / rel).mkdir(parents=True, exist_ok=True)
    for rel in ("Assets/Fonts", "Assets/Music", "Assets/SFX", "Assets/Transitions", "Assets/Overlays", "Config", "Workflows", "scripts"):
        (STUDIO_ROOT / rel).mkdir(parents=True, exist_ok=True)
    get_temp_dir()


def verify_dependencies() -> dict:
    """Verify Python modules, FFmpeg/FFprobe, fonts, and system resources."""
    ensure_directories()
    res = check_system_resources()

    modules_status = {}
    all_ok = True
    for mod_name, pkg_name in REQUIRED_MODULES:
        try:
            mod = importlib.import_module(mod_name)
            ver = getattr(mod, "__version__", "installed")
            modules_status[pkg_name] = {"ok": True, "version": str(ver), "required": True}
        except Exception as exc:
            all_ok = False
            modules_status[pkg_name] = {"ok": False, "error": str(exc), "required": True}

    for mod_name, pkg_name in OPTIONAL_MODULES:
        try:
            mod = importlib.import_module(mod_name)
            ver = getattr(mod, "__version__", "installed")
            modules_status[pkg_name] = {"ok": True, "version": str(ver), "required": False}
        except Exception as exc:
            modules_status[pkg_name] = {"ok": False, "error": str(exc), "required": False}

    ffmpeg_ok = False
    ffprobe_ok = False
    ffmpeg_path = None
    ffprobe_path = None
    ffmpeg_ver = ""
    try:
        ffmpeg_path = get_ffmpeg_bin()
        proc = run_cmd([ffmpeg_path, "-version"], timeout=15)
        if proc.returncode == 0:
            ffmpeg_ok = True
            ffmpeg_ver = proc.stdout.splitlines()[0].strip()
    except Exception:
        ffmpeg_ok = False

    try:
        ffprobe_path = get_ffprobe_bin()
        ffprobe_ok = True
    except Exception:
        ffprobe_ok = False

    if not (ffmpeg_ok and ffprobe_ok):
        all_ok = False

    cuda_available = False
    try:
        import ctranslate2  # type: ignore

        cuda_available = ctranslate2.get_cuda_device_count() > 0
    except Exception:
        try:
            import torch  # type: ignore

            cuda_available = bool(torch.cuda.is_available())
        except Exception:
            cuda_available = False

    font_found = resolve_font_path()
    report = {
        "status": "READY" if all_ok else "ISSUES_FOUND",
        "os": platform.platform(),
        "python": platform.python_version(),
        "python_executable": sys.executable,
        "studio_root": str(STUDIO_ROOT),
        "data_root": str(DATA_ROOT),
        "temp_dir": str(get_temp_dir()),
        "cpu_cores": res["cpu_cores"],
        "ram_total_gb": res["ram_total_gb"],
        "ram_available_gb": res["ram_available_gb"],
        "disk_free_gb": res["disk_free_gb"],
        "cuda_available": cuda_available,
        "resolved_font": str(font_found) if font_found else "fontconfig_default",
        "ffmpeg": {"ok": ffmpeg_ok, "path": ffmpeg_path, "version": ffmpeg_ver},
        "ffprobe": {"ok": ffprobe_ok, "path": ffprobe_path},
        "python_packages": modules_status,
        "node_path": shutil.which("node"),
    }

    report_path = get_export_dir() / "Project_Files" / "environment_check.json"
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(json.dumps(report, indent=2), encoding="utf-8")
    return report


if __name__ == "__main__":
    result = verify_dependencies()
    print(json.dumps(result, indent=2))
    if result["status"] != "READY":
        sys.exit(1)
