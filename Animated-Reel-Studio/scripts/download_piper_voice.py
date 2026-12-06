"""Download a free MIT-licensed Piper ONNX voice model into assets/voices/."""

from __future__ import annotations

import sys
import urllib.request
from pathlib import Path

STUDIO_ROOT = Path(__file__).resolve().parent.parent
VOICE_DIR = STUDIO_ROOT / "assets" / "voices"

DEFAULT_ONNX_URL = (
    "https://huggingface.co/rhasspy/piper-voices/resolve/main/"
    "en/en_US/lessac/medium/en_US-lessac-medium.onnx"
)
DEFAULT_JSON_URL = DEFAULT_ONNX_URL + ".json"


def download_voice(voice_name: str = "en_US-lessac-medium") -> tuple[Path, Path]:
    VOICE_DIR.mkdir(parents=True, exist_ok=True)
    onnx_path = VOICE_DIR / f"{voice_name}.onnx"
    json_path = VOICE_DIR / f"{voice_name}.onnx.json"

    if not onnx_path.exists():
        print(f"Downloading {voice_name}.onnx (~63 MB)...")
        urllib.request.urlretrieve(DEFAULT_ONNX_URL, str(onnx_path))
    if not json_path.exists():
        print(f"Downloading {voice_name}.onnx.json...")
        urllib.request.urlretrieve(DEFAULT_JSON_URL, str(json_path))
    print(f"Piper voice ready: {onnx_path}")
    return onnx_path, json_path


if __name__ == "__main__":
    v = sys.argv[1] if len(sys.argv) > 1 else "en_US-lessac-medium"
    download_voice(v)
