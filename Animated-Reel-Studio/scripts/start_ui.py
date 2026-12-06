"""Start the lightweight local Animated-Reel-Studio web control panel."""

from __future__ import annotations

import sys
from pathlib import Path

import uvicorn

STUDIO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(STUDIO_ROOT))

if __name__ == "__main__":
    uvicorn.run("app.ui.server:app", host="127.0.0.1", port=8765, reload=False)
