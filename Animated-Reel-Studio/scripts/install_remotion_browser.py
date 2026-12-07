"""Install and verify Remotion's official Chrome Headless Shell browser."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

STUDIO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(STUDIO_ROOT))

from app.common import diagnose_browser, find_remotion_downloaded_browser, get_remotion_version  # noqa: E402


def _list_remotion_cache(studio_root: Path) -> list[str]:
    rem_dir = studio_root / "node_modules" / ".remotion"
    if not rem_dir.exists():
        return []
    items = []
    for p in sorted(rem_dir.rglob("*")):
        rel = p.relative_to(rem_dir).as_posix()
        if p.is_dir():
            if rel.count("/") <= 2:
                items.append(rel + "/")
        elif "chrome" in p.name.lower() or "headless" in p.name.lower() or rel.count("/") <= 2:
            items.append(f"{rel} ({p.stat().st_size} bytes)")
    return items[:40]


def install_remotion_browser() -> dict:
    node_bin = shutil.which("node")
    if not node_bin:
        raise RuntimeError("Node.js not found on PATH.")
    if not (STUDIO_ROOT / "node_modules" / "@remotion" / "renderer").exists():
        raise RuntimeError("@remotion/renderer not installed. Run npm install first.")

    print("Remotion version:", get_remotion_version(STUDIO_ROOT))
    print("ARS_BROWSER_EXECUTABLE (before):", os.environ.get("ARS_BROWSER_EXECUTABLE"))

    # If a cached Remotion browser exists but cannot launch, clear it so ensureBrowser() downloads cleanly
    existing_dl = find_remotion_downloaded_browser(STUDIO_ROOT)
    if existing_dl:
        pre_diag = diagnose_browser(existing_dl, studio_root=STUDIO_ROOT)
        if not pre_diag["headless_launch_ok"]:
            print("Existing Remotion browser cache failed headless check; clearing:", STUDIO_ROOT / "node_modules" / ".remotion")
            shutil.rmtree(STUDIO_ROOT / "node_modules" / ".remotion", ignore_errors=True)

    js = (
        "const { ensureBrowser } = require('@remotion/renderer');"
        "ensureBrowser({ logLevel: 'info', browserExecutable: null })"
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
    if proc.stdout:
        print(proc.stdout.strip())
    if proc.stderr:
        print(proc.stderr.strip(), file=sys.stderr)
    if proc.returncode != 0:
        raise RuntimeError(f"Remotion ensureBrowser() failed (rc={proc.returncode})")

    ensure_status = {}
    for line in proc.stdout.splitlines():
        if line.startswith("ENSURE_BROWSER_RESULT:"):
            ensure_status = json.loads(line.split("ENSURE_BROWSER_RESULT:", 1)[1])

    cache_tree = _list_remotion_cache(STUDIO_ROOT)
    downloaded_path = ensure_status.get("path") or (
        str(find_remotion_downloaded_browser(STUDIO_ROOT)) if find_remotion_downloaded_browser(STUDIO_ROOT) else None
    )
    diag = diagnose_browser(downloaded_path, studio_root=STUDIO_ROOT)
    result = {
        "ensure_status": ensure_status,
        "remotion_cache_contents": cache_tree,
        "diagnostics": diag,
    }
    print(json.dumps(result, indent=2))

    if not diag["exists"] or not diag["is_executable"] or diag["is_snap_stub"] or not diag["headless_launch_ok"]:
        raise RuntimeError(f"Downloaded browser failed verification: {diag}")
    return result


if __name__ == "__main__":
    install_remotion_browser()
