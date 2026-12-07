"""Environment & dependency check for Animated-Reel-Studio."""

from __future__ import annotations

import importlib
import json
import sys
from pathlib import Path

STUDIO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(STUDIO_ROOT))

from app.audio.assets_manifest import ensure_default_audio_assets  # noqa: E402
from app.audio.tts import resolve_voice_model_path  # noqa: E402
from app.common import check_system_resources, diagnose_browser  # noqa: E402


def verify_studio() -> dict:
    sys_info = check_system_resources()
    ensure_default_audio_assets()

    pkgs = {}
    for mod in ("yaml", "pydantic", "jsonschema", "psutil", "numpy", "scipy", "cv2", "PIL", "piper", "faster_whisper", "fastapi", "uvicorn"):
        try:
            m = importlib.import_module(mod)
            pkgs[mod] = {"ok": True, "version": str(getattr(m, "__version__", "installed"))}
        except Exception as exc:
            pkgs[mod] = {"ok": False, "error": str(exc)}

    voice_path = resolve_voice_model_path()
    node_modules_ok = (STUDIO_ROOT / "node_modules" / "remotion").exists()
    browser_diag = diagnose_browser(studio_root=STUDIO_ROOT)
    ready = bool(
        sys_info["ffmpeg"]
        and sys_info["ffprobe"]
        and sys_info["node"]
        and node_modules_ok
        and pkgs["piper"]["ok"]
        and browser_diag["exists"]
        and not browser_diag["is_snap_stub"]
        and browser_diag["headless_launch_ok"]
    )

    return {
        "status": "READY" if ready else "PARTIAL",
        "system": sys_info,
        "node_modules_ready": node_modules_ok,
        "browser_diagnostics": browser_diag,
        "piper_voice_model": {"path": str(voice_path), "exists": voice_path.exists()},
        "python_packages": pkgs,
    }


if __name__ == "__main__":
    print(json.dumps(verify_studio(), indent=2))
