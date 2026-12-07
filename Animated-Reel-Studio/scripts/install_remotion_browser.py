"""Install and verify Remotion's official Chrome Headless Shell browser."""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
from pathlib import Path

STUDIO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(STUDIO_ROOT))

from app.common import diagnose_browser, find_remotion_downloaded_browser  # noqa: E402


def install_remotion_browser() -> dict:
    node_bin = shutil.which("node")
    if not node_bin:
        raise RuntimeError("Node.js not found on PATH.")
    if not (STUDIO_ROOT / "node_modules" / "@remotion" / "renderer").exists():
        raise RuntimeError("@remotion/renderer not installed. Run npm install first.")

    js = (
        "const { ensureBrowser } = require('@remotion/renderer');"
        "ensureBrowser({ logLevel: 'info' })"
        ".then(s => { console.log('ENSURE_BROWSER_RESULT:' + JSON.stringify(s)); process.exit(0); })"
        ".catch(e => { console.error(e); process.exit(1); });"
    )
    proc = subprocess.run(
        [node_bin, "-e", js],
        cwd=str(STUDIO_ROOT),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=600,
    )
    if proc.returncode != 0:
        raise RuntimeError(f"Remotion ensureBrowser() failed:\n{proc.stdout}\n{proc.stderr}")

    ensure_status = {}
    for line in proc.stdout.splitlines():
        if line.startswith("ENSURE_BROWSER_RESULT:"):
            ensure_status = json.loads(line.split("ENSURE_BROWSER_RESULT:", 1)[1])

    downloaded_path = ensure_status.get("path") or find_remotion_downloaded_browser(STUDIO_ROOT)
    diag = diagnose_browser(downloaded_path, studio_root=STUDIO_ROOT)
    result = {"ensure_status": ensure_status, "diagnostics": diag}
    print(json.dumps(result, indent=2))

    if not diag["exists"] or not diag["is_executable"] or diag["is_snap_stub"] or not diag["headless_launch_ok"]:
        raise RuntimeError(f"Downloaded browser failed verification: {diag}")
    return result


if __name__ == "__main__":
    install_remotion_browser()
