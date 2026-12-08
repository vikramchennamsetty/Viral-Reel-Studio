"""CLI entry point for daily scheduled Animated-Reel-Studio production."""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

STUDIO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(STUDIO_ROOT))

from app.queue.daily_scheduler import run_daily_production  # noqa: E402
from app.queue.drive_sync import GoogleDriveSync, build_drive_service, check_drive_auth_from_env  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description="Animated-Reel-Studio Daily Production Runner")
    parser.add_argument("--drive-root", type=str, default=os.environ.get("ARS_DRIVE_ROOT", str(STUDIO_ROOT / "output" / "drive_local")))
    parser.add_argument("--work-dir", type=str, default="/tmp/ars_daily_work")
    parser.add_argument("--queue-file", type=str, default=None)
    parser.add_argument("--count", type=int, default=2, help="Number of distinct topics to render per run (default: 2)")
    parser.add_argument("--retry-failed", action="store_true")
    parser.add_argument("--smoke-duration", action="store_true", help="Allow <60s durations for quick smoke tests")
    parser.add_argument("--dry-run", action="store_true", help="Select topics without rendering MP4s")
    parser.add_argument("--no-ollama", action="store_true")
    parser.add_argument("--sync-drive", action="store_true", help="Pull state from and push outputs to Google Drive API using env secrets")
    parser.add_argument("--check-drive-auth", action="store_true", help="Verify Google Drive secrets & root folder access and exit")
    args = parser.parse_args()

    if args.check_drive_auth:
        auth_status = check_drive_auth_from_env()
        if not auth_status["configured"]:
            print(json.dumps(auth_status, indent=2))
            return 1
        service, root_id = build_drive_service()
        meta = GoogleDriveSync(service, root_id).verify_root_access()
        print(json.dumps({"ok": True, "auth_mode": auth_status["auth_mode"], "root_folder": meta}, indent=2))
        return 0

    drive_root = Path(args.drive_root).resolve()
    work_root = Path(args.work_dir).resolve()
    queue_path = Path(args.queue_file).resolve() if args.queue_file else None

    drive_client: GoogleDriveSync | None = None
    if args.sync_drive:
        service, root_id = build_drive_service()
        drive_client = GoogleDriveSync(service, root_id)
        pull_res = drive_client.pull_state(drive_root)
        print(json.dumps({"drive_pull": pull_res}))

    summary = run_daily_production(
        drive_root=drive_root,
        work_root=work_root,
        queue_path=queue_path,
        count=args.count,
        prefer_ollama=not args.no_ollama,
        retry_failed=args.retry_failed,
        allow_short_smoke=args.smoke_duration,
        dry_run=args.dry_run,
    )

    if drive_client is not None and not args.dry_run:
        push_res = drive_client.push_outputs(drive_root)
        summary["drive_push"] = push_res

    print(json.dumps(summary, indent=2))
    return 0 if summary["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
