"""CLI runner for Animated-Reel-Studio (single reel or Google Drive queue)."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

STUDIO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(STUDIO_ROOT))

from app.pipeline import run_animated_reel_project  # noqa: E402
from app.queue.drive_queue import process_drive_queue  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description="Animated-Reel-Studio CLI")
    parser.add_argument("--topic", type=str, default=None, help="Topic for single reel generation")
    parser.add_argument("--script-file", type=str, default=None, help="Optional custom script file")
    parser.add_argument("--category", type=str, default=None)
    parser.add_argument("--style", type=str, default=None)
    parser.add_argument("--voice", type=str, default=None)
    parser.add_argument("--mood", type=str, default=None)
    parser.add_argument("--duration", type=float, default=70.0)
    parser.add_argument("--manual-voiceover", type=str, default=None)
    parser.add_argument("--project-id", type=str, default=None)
    parser.add_argument("--drive-root", type=str, default=None, help="Process Google Drive queue instead of single topic")
    parser.add_argument("--work-dir", type=str, default="/content/ars_work")
    parser.add_argument("--retry-failed", action="store_true")
    parser.add_argument("--no-ollama", action="store_true")
    args = parser.parse_args()

    if args.drive_root:
        summary = process_drive_queue(
            drive_root=Path(args.drive_root).resolve(),
            work_root=Path(args.work_dir).resolve(),
            retry_failed=args.retry_failed,
            prefer_ollama=not args.no_ollama,
        )
        print(json.dumps(summary, indent=2))
        return 0 if summary["failed_count"] == 0 else 1

    if not args.topic:
        parser.error("Provide either --topic or --drive-root")

    script_txt = Path(args.script_file).read_text(encoding="utf-8") if args.script_file else None
    res = run_animated_reel_project(
        topic=args.topic,
        project_id=args.project_id,
        custom_script=script_txt,
        category=args.category,
        style=args.style,
        voice=args.voice,
        music_mood=args.mood,
        target_duration_sec=args.duration,
        manual_voiceover_path=Path(args.manual_voiceover) if args.manual_voiceover else None,
        prefer_ollama=not args.no_ollama,
    )
    print(json.dumps(res["manifest"], indent=2))
    return 0 if res["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
