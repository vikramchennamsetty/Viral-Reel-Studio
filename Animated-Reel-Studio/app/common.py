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


def _resolve_studio_root(studio_root: str | Path | None = None) -> Path:
    return Path(studio_root).resolve() if studio_root else STUDIO_ROOT.resolve()


def is_snap_stub(browser_path: str | Path) -> bool:
    """Detect Ubuntu Snap wrapper scripts/symlinks such as /usr/bin/chromium-browser."""
    bp = Path(browser_path)
    try:
        if not bp.exists() or not bp.is_file():
            return False
        resolved_str = str(bp.resolve()).lower()
        if resolved_str.endswith("/snap") or "/snap/" in resolved_str or "chromium-browser" in bp.name.lower():
            if bp.stat().st_size <= 65536:
                snippet = bp.read_text(encoding="utf-8", errors="ignore").lower()
                if (
                    "requires the chromium snap" in snippet
                    or "snap install chromium" in snippet
                    or "/snap/bin/chromium" in snippet
                    or "snap" in resolved_str
                ):
                    return True
            if resolved_str.endswith("/snap") or "/snap/" in resolved_str:
                return True
        if bp.stat().st_size <= 65536:
            snippet = bp.read_text(encoding="utf-8", errors="ignore").lower()
            if (
                "requires the chromium snap" in snippet
                or "snap install chromium" in snippet
                or "/snap/bin/chromium" in snippet
            ):
                return True
        # Probe --version on POSIX to catch compiled Snap wrapper binaries
        if platform.system().lower() != "windows":
            proc = subprocess.run(
                [str(bp), "--version"],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=8,
            )
            out = (proc.stdout + "\n" + proc.stderr).lower()
            if "requires the chromium snap" in out or "snap install chromium" in out:
                return True
    except OSError:
        return False
    except Exception:
        return False
    return False


def find_remotion_downloaded_browser(studio_root: str | Path | None = None) -> Path | None:
    """Locate Remotion-managed chrome-headless-shell inside node_modules/.remotion."""
    root = _resolve_studio_root(studio_root)
    remotion_cache = root / "node_modules" / ".remotion"
    if not remotion_cache.exists():
        return None
    target_names = (
        {"chrome-headless-shell.exe", "chrome.exe"}
        if platform.system().lower() == "windows"
        else {"chrome-headless-shell", "chrome", "headless_shell"}
    )
    for cand in sorted(remotion_cache.rglob("*")):
        if cand.is_file() and cand.name in target_names:
            if platform.system().lower() == "windows" or os.access(cand, os.X_OK):
                return cand
    return None


def _is_usable_browser_file(path: str | Path) -> bool:
    p = Path(path)
    if not p.exists() or not p.is_file():
        return False
    if is_snap_stub(p):
        return False
    if platform.system().lower() != "windows" and not os.access(p, os.X_OK):
        return False
    return True


def find_browser_executable(studio_root: str | Path | None = None) -> str | None:
    """Locate a real Chrome/Chromium/Chrome-Headless-Shell executable, rejecting Snap stubs."""
    env_b = os.environ.get("ARS_BROWSER_EXECUTABLE")
    if env_b:
        p = Path(env_b)
        if _is_usable_browser_file(p):
            return str(p)
        return None

    remotion_browser = find_remotion_downloaded_browser(studio_root=studio_root)
    if remotion_browser and _is_usable_browser_file(remotion_browser):
        return str(remotion_browser)

    candidates: list[str | None] = [
        shutil.which("google-chrome"),
        shutil.which("google-chrome-stable"),
        shutil.which("chromium"),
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
        # Never auto-select /usr/bin/chromium-browser (commonly an Ubuntu Snap stub in Colab)
        candidates.extend(
            [
                "/usr/bin/google-chrome",
                "/usr/bin/google-chrome-stable",
                "/usr/bin/chromium",
            ]
        )

    for cand in candidates:
        if not cand:
            continue
        p = Path(cand)
        if _is_usable_browser_file(p):
            return str(p)
    return None


def get_browser_version_args(system_name: str | None = None) -> list[str]:
    """Return flags for querying browser --version safely on Linux/root vs Windows."""
    sys_name = (system_name or platform.system()).lower()
    if sys_name != "windows":
        # Running Chrome/chrome-headless-shell as root (e.g. Google Colab) requires --no-sandbox even for --version.
        return ["--no-sandbox", "--version"]
    return ["--version"]


def get_browser_headless_args(system_name: str | None = None) -> list[str]:
    """Return headless probe flags aligned with Remotion's platform launch settings."""
    sys_name = (system_name or platform.system()).lower()
    if sys_name != "windows":
        return [
            "--headless",
            "--no-sandbox",
            "--disable-setuid-sandbox",
            "--disable-gpu",
            "--disable-dev-shm-usage",
            "--no-zygote",
            "--dump-dom",
            "about:blank",
        ]
    # Keep existing Windows headless probe behavior unchanged.
    return [
        "--headless",
        "--no-sandbox",
        "--disable-gpu",
        "--disable-dev-shm-usage",
        "--dump-dom",
        "about:blank",
    ]


def get_browser_version(browser_path: str | Path) -> str:
    """Query browser version cleanly across Linux (including root) and Windows."""
    bp = Path(browser_path)
    if not bp.exists() or is_snap_stub(bp):
        return "unavailable (missing or Snap stub)"
    version_args = get_browser_version_args()
    try:
        proc = subprocess.run(
            [str(bp), *version_args],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=10,
        )
        combined = (proc.stdout + "\n" + proc.stderr).strip()
        if "snap" in combined.lower():
            return f"snap-stub-error: {combined}"
        if proc.returncode == 0 and proc.stdout.strip():
            return proc.stdout.strip().splitlines()[0]
        if platform.system().lower() != "windows" and combined:
            return f"version-check-error (rc={proc.returncode}): {combined[-300:]}"
    except Exception as exc:
        return f"version-check-error: {exc}"

    if platform.system().lower() == "windows":
        for child in sorted(bp.parent.iterdir(), reverse=True):
            if child.is_dir() and child.name[0].isdigit() and "." in child.name:
                return f"Chrome/Edge {child.name}"
    return "unknown"


def test_browser_headless(browser_path: str | Path, timeout: int = 20) -> tuple[bool, str]:
    """Verify the browser binary can actually launch in headless mode."""
    bp = Path(browser_path)
    if not bp.exists() or not bp.is_file():
        return False, f"Browser executable does not exist: {bp}"
    if is_snap_stub(bp):
        return False, f"Browser path is an unusable Ubuntu Snap stub: {bp}"
    if platform.system().lower() != "windows" and not os.access(bp, os.X_OK):
        return False, f"Browser executable lacks execute permission: {bp}"

    try:
        proc = subprocess.run(
            [str(bp), *get_browser_headless_args()],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
        )
        out_all = (proc.stdout + "\n" + proc.stderr).strip()
        if "requires the chromium snap" in out_all.lower() or "snap install chromium" in out_all.lower():
            return False, out_all
        if proc.returncode == 0 and "<html" in proc.stdout.lower():
            return True, "headless_launch_ok"
        if proc.returncode == 0:
            return True, "headless_launch_ok"
        return False, f"Exit code {proc.returncode}: {out_all[-400:]}"
    except Exception as exc:
        return False, str(exc)


def get_remotion_version(studio_root: str | Path | None = None) -> str:
    root = _resolve_studio_root(studio_root)
    pkg = root / "node_modules" / "remotion" / "package.json"
    if pkg.exists():
        try:
            return str(json.loads(pkg.read_text(encoding="utf-8")).get("version", "unknown"))
        except Exception:
            return "unknown"
    return "not_installed"


def diagnose_browser(browser_path: str | Path | None = None, studio_root: str | Path | None = None) -> dict[str, Any]:
    """Gather complete pre-render browser and Remotion diagnostics."""
    resolved_str = str(browser_path) if browser_path else find_browser_executable(studio_root=studio_root)
    rem_ver = get_remotion_version(studio_root=studio_root)
    launch_flags = get_browser_headless_args()
    if not resolved_str:
        return {
            "executable": None,
            "exists": False,
            "is_executable": False,
            "is_snap_stub": False,
            "version": None,
            "headless_launch_ok": False,
            "headless_error": "No valid browser executable found.",
            "launch_flags": launch_flags,
            "remotion_version": rem_ver,
        }
    p = Path(resolved_str)
    exists = p.exists() and p.is_file()
    is_exec = exists and (platform.system().lower() == "windows" or os.access(p, os.X_OK))
    snap = is_snap_stub(p) if exists else False
    ver = get_browser_version(p) if exists else None
    hl_ok, hl_msg = test_browser_headless(p) if exists else (False, "Executable missing")
    return {
        "executable": str(p),
        "exists": exists,
        "is_executable": is_exec,
        "is_snap_stub": snap,
        "version": ver,
        "headless_launch_ok": hl_ok,
        "headless_error": None if hl_ok else hl_msg,
        "launch_flags": launch_flags,
        "remotion_version": rem_ver,
    }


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
