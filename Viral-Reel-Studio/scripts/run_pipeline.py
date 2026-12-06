"""Main end-to-end Viral-Reel-Studio orchestrator (Local & Cloud/Colab compatible)."""

from __future__ import annotations

import argparse
import csv
import datetime as dt
import hashlib
import json
import os
import sys
from pathlib import Path
from typing import Any

# Parse path-override flags early so common.py picks up VRS_* env vars on import
def _bootstrap_env_from_argv() -> None:
    parser = argparse.ArgumentParser(add_help=False)
    parser.add_argument("--data-dir", type=str, default=None)
    parser.add_argument("--raw-dir", type=str, default=None)
    parser.add_argument("--export-dir", type=str, default=None)
    parser.add_argument("--temp-dir", type=str, default=None)
    parser.add_argument("--cache-dir", type=str, default=None)
    known, _ = parser.parse_known_args()
    if known.data_dir:
        os.environ["VRS_DATA_DIR"] = known.data_dir
    if known.raw_dir:
        os.environ["VRS_RAW_DIR"] = known.raw_dir
    if known.export_dir:
        os.environ["VRS_EXPORT_DIR"] = known.export_dir
    if known.temp_dir:
        os.environ["VRS_TEMP_DIR"] = known.temp_dir
    if known.cache_dir:
        os.environ["VRS_CACHE_DIR"] = known.cache_dir


_bootstrap_env_from_argv()

sys.path.insert(0, str(Path(__file__).resolve().parent))
from analyze_media import analyze_all_media  # noqa: E402
from audio_processor import prepare_mixed_audio  # noqa: E402
from common import (  # noqa: E402
    DATA_ROOT,
    ffprobe_inspect,
    get_export_dir,
    get_logger,
    get_temp_dir,
    load_settings,
    parse_fps_choice,
    scan_raw_footage,
)
from edit_video import build_video_filtergraph  # noqa: E402
from generate_captions import build_captions  # noqa: E402
from quality_check import run_quality_check  # noqa: E402
from render import render_final_reel  # noqa: E402
from select_clips import build_jobs_from_media  # noqa: E402
from style_analyzer import analyze_style_references  # noqa: E402
from transcribe import align_script_to_duration, generate_edge_tts, transcribe_media  # noqa: E402

logger = get_logger("run_pipeline")


def _input_signature(media_report: dict[str, Any]) -> str:
    """Compute stable hash of source inputs so unchanged files are not re-rendered blindly."""
    items = []
    for v in media_report.get("videos", []):
        items.append(("v", v["name"], v.get("fingerprint", ""), v.get("size_bytes", 0)))
    for a in media_report.get("audio", []):
        items.append(("a", a["name"], a.get("fingerprint", ""), a.get("size_bytes", 0)))
    for i in media_report.get("images", []):
        items.append(("i", i["name"], i.get("width", 0), i.get("height", 0)))
    for s in media_report.get("scripts", []):
        items.append(("s", s["name"], len(s.get("content", ""))))
    raw = json.dumps(items, sort_keys=True)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16]


def _load_batch_state(state_path: Path) -> dict[str, Any]:
    if not state_path.exists():
        return {"completed_signatures": {}, "failed_jobs": {}}
    try:
        return json.loads(state_path.read_text(encoding="utf-8"))
    except Exception:
        return {"completed_signatures": {}, "failed_jobs": {}}


def _save_batch_state(state_path: Path, state: dict[str, Any]) -> None:
    state_path.parent.mkdir(parents=True, exist_ok=True)
    state_path.write_text(json.dumps(state, indent=2), encoding="utf-8")


def _append_job_csv(csv_path: Path, row: dict[str, Any]) -> None:
    """Append job result to local CSV tracker."""
    csv_path.parent.mkdir(parents=True, exist_ok=True)
    fieldnames = [
        "timestamp",
        "job_id",
        "mode",
        "preset",
        "status",
        "duration_sec",
        "resolution",
        "fps",
        "output_path",
        "qc_passed",
    ]
    write_header = not csv_path.exists()
    with csv_path.open("a", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=fieldnames)
        if write_header:
            writer.writeheader()
        writer.writerow({k: row.get(k, "") for k in fieldnames})


def run_single_job(
    plan: dict[str, Any],
    media_report: dict[str, Any],
    transcripts: dict[str, dict[str, Any]],
    settings: dict[str, Any],
    enable_tts: bool = False,
    overwrite: bool = False,
) -> dict[str, Any]:
    """Execute captions, audio, render, quality check, and 1-pass auto-repair if QC fails."""
    job_id = plan["job_id"]
    clips = plan.get("clips", [])
    if not clips:
        return {"job_id": job_id, "ok": False, "error": "No usable clips in edit plan."}

    segments: list[dict[str, Any]] = []
    primary_audio = plan.get("primary_audio_path")
    if primary_audio and primary_audio in transcripts:
        segments = transcripts[primary_audio].get("segments", [])
    else:
        for v in media_report.get("videos", []):
            tr = transcripts.get(v["path"], {})
            if tr.get("segments"):
                segments.extend(tr["segments"])

    tts_cfg = settings.get("tts", {})
    scripts = media_report.get("scripts", [])
    if (
        not segments
        and not primary_audio
        and scripts
        and (enable_tts or (tts_cfg.get("enabled", False) and tts_cfg.get("only_when_no_speech_and_script_present", True)))
        and plan["mode"] != "MOVIE_EDIT"
    ):
        tts_out = get_temp_dir() / f"{job_id}_tts.mp3"
        if generate_edge_tts(scripts[0]["content"], tts_out):
            tts_probe = ffprobe_inspect(tts_out)
            plan["primary_audio_path"] = str(tts_out)
            if tts_probe.get("duration", 0) > 0:
                plan["target_duration"] = min(float(settings["output"]["hard_max_duration"]), tts_probe["duration"])
            tr_tts = transcribe_media(tts_out, f"{job_id}_tts")
            segments = tr_tts.get("segments") or align_script_to_duration(
                scripts[0]["content"], plan["target_duration"]
            )

    if not segments and scripts:
        segments = align_script_to_duration(scripts[0]["content"], plan["target_duration"])

    src_fps = 30.0
    if len(media_report.get("videos", [])) == 1:
        src_fps = float(media_report["videos"][0].get("fps", 30.0))
    target_fps = parse_fps_choice(src_fps, settings)

    caption_info = build_captions(job_id, segments, plan, plan["style"])

    has_speech = bool(segments) or bool(plan.get("primary_audio_path"))
    mixed_wav = prepare_mixed_audio(job_id, plan, has_speech=has_speech)
    expect_audio = mixed_wav is not None

    video_spec = build_video_filtergraph(job_id, plan, caption_info, target_fps)
    render_res = render_final_reel(
        job_id=job_id,
        video_spec=video_spec,
        audio_wav_path=mixed_wav,
        target_fps=target_fps,
        output_stem=job_id,
        overwrite=overwrite,
    )
    if not render_res.get("ok"):
        return {"job_id": job_id, "ok": False, "error": render_res.get("error")}

    out_mp4 = Path(render_res["output_path"])
    ass_path = Path(caption_info["ass_path"]) if caption_info.get("ass_path") else None
    qc_report = run_quality_check(job_id, out_mp4, ass_path=ass_path, expect_audio=expect_audio)

    if not qc_report.get("technical_validation_passed") and int(settings.get("quality_check", {}).get("auto_repair_attempts", 1)) > 0:
        logger.warning("QC failed for %s; attempting automatic repair pass.", job_id)
        checks = qc_report.get("checks", {})
        if not checks.get("captions_safe", True):
            plan["style"]["captions_enabled"] = False
            caption_info = {"enabled": False, "ass_path": None}
        if not checks.get("no_excessive_black_frames", True):
            plan["style"]["transition_type"] = "cut"
            plan["style"]["color_grade"]["brightness"] = 0.03
        video_spec = build_video_filtergraph(job_id, plan, caption_info, target_fps)
        render_res = render_final_reel(
            job_id=job_id,
            video_spec=video_spec,
            audio_wav_path=mixed_wav,
            target_fps=target_fps,
            output_stem=out_mp4.stem,
            overwrite=True,
        )
        if render_res.get("ok"):
            out_mp4 = Path(render_res["output_path"])
            qc_report = run_quality_check(job_id, out_mp4, ass_path=ass_path if caption_info.get("enabled") else None, expect_audio=expect_audio)

    if mixed_wav and mixed_wav.exists():
        mixed_wav.unlink(missing_ok=True)

    return {
        "job_id": job_id,
        "ok": True,
        "mode": plan["mode"],
        "preset": plan["preset"],
        "output_path": str(out_mp4),
        "preview_path": render_res.get("preview_path"),
        "ass_path": caption_info.get("ass_path"),
        "srt_path": caption_info.get("srt_path"),
        "qc_report": qc_report,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Viral-Reel-Studio One-Trigger Production Pipeline")
    parser.add_argument("--preset", type=str, default=None, help="Force preset name (e.g., CINEMATIC, FAST_PACED)")
    parser.add_argument("--job-id", type=str, default=None, help="Optional explicit job ID override")
    parser.add_argument("--data-dir", type=str, default=None, help="Override data directory root")
    parser.add_argument("--raw-dir", type=str, default=None, help="Override Raw_Footage directory")
    parser.add_argument("--export-dir", type=str, default=None, help="Override Export directory")
    parser.add_argument("--temp-dir", type=str, default=None, help="Override temporary processing directory")
    parser.add_argument("--cache-dir", type=str, default=None, help="Override model cache directory")
    parser.add_argument("--force", action="store_true", help="Process inputs even if already rendered previously")
    parser.add_argument("--overwrite", action="store_true", help="Overwrite existing output filenames")
    parser.add_argument("--tts", action="store_true", help="Enable TTS when script exists without speech")
    parser.add_argument("--skip-style-scan", action="store_true", help="Skip scanning Style_Reference/")
    args = parser.parse_args()

    settings = load_settings()
    sources = scan_raw_footage()
    total_inputs = sum(len(v) for v in sources.values())
    if total_inputs == 0:
        msg = {
            "status": "NO_INPUTS",
            "message": "Raw_Footage is empty. Place videos, audio, images, or scripts into Raw_Footage/ and run CREATE REEL again.",
        }
        print(json.dumps(msg, indent=2))
        return 0

    if not args.skip_style_scan:
        analyze_style_references()

    scan_id = args.job_id or "latest_scan"
    media_report = analyze_all_media(sources, job_id=scan_id)

    if not media_report["videos"] and not media_report["images"] and not media_report["audio"]:
        missing = ["Visual footage in Raw_Footage/Videos/ or Raw_Footage/Images/"]
        if not media_report["scripts"] and media_report["topics"]:
            missing.append("Optional script in Raw_Footage/Scripts/ (or enable --tts)")
        msg = {
            "status": "MISSING_ESSENTIAL_ASSETS",
            "mode": "TOPIC_BASED",
            "topics_found": [t["name"] for t in media_report["topics"]],
            "scripts_found": [s["name"] for s in media_report["scripts"]],
            "missing_assets": missing,
            "message": "Only topic/script text was found without visual footage. Add source video or images to Raw_Footage/ before rendering.",
        }
        print(json.dumps(msg, indent=2))
        return 2

    export_dir = get_export_dir()
    state_path = DATA_ROOT / settings.get("batch", {}).get("state_file", "Export/Project_Files/batch_state.json")
    if os.environ.get("VRS_EXPORT_DIR"):
        state_path = export_dir / "Project_Files" / "batch_state.json"
    csv_path = export_dir / "Project_Files" / "jobs_history.csv"
    state = _load_batch_state(state_path)
    sig = _input_signature(media_report)

    if not args.force and settings.get("batch", {}).get("skip_already_exported", True):
        prev = state.get("completed_signatures", {}).get(sig)
        if prev and all(Path(p).exists() for p in prev.get("outputs", [])):
            msg = {
                "status": "NOTHING_NEW",
                "message": "All current Raw_Footage inputs were already exported. Add new files or pass --force to re-render.",
                "previous_outputs": prev.get("outputs", []),
            }
            print(json.dumps(msg, indent=2))
            return 0

    transcripts: dict[str, dict[str, Any]] = {}
    for v in media_report["videos"]:
        if v.get("has_audio") and not v.get("audio_analysis", {}).get("is_silent_track", False):
            transcripts[v["path"]] = transcribe_media(Path(v["path"]), args.job_id or Path(v["name"]).stem)
    for a in media_report["audio"]:
        if not a.get("audio_analysis", {}).get("is_silent_track", False):
            transcripts[a["path"]] = transcribe_media(Path(a["path"]), args.job_id or Path(a["name"]).stem)

    jobs = build_jobs_from_media(media_report, transcripts, preset_override=args.preset)
    if args.job_id and len(jobs) == 1:
        jobs[0]["job_id"] = args.job_id

    results: list[dict[str, Any]] = []
    outputs_for_sig: list[str] = []

    for plan in jobs:
        job_res = run_single_job(
            plan=plan,
            media_report=media_report,
            transcripts=transcripts,
            settings=settings,
            enable_tts=args.tts,
            overwrite=args.overwrite,
        )
        results.append(job_res)
        if job_res.get("ok"):
            outputs_for_sig.append(job_res["output_path"])
            qc = job_res.get("qc_report", {})
            _append_job_csv(
                csv_path,
                {
                    "timestamp": dt.datetime.now(dt.timezone.utc).isoformat(),
                    "job_id": job_res["job_id"],
                    "mode": job_res["mode"],
                    "preset": job_res["preset"],
                    "status": "COMPLETED",
                    "duration_sec": qc.get("duration_sec"),
                    "resolution": qc.get("resolution"),
                    "fps": qc.get("fps"),
                    "output_path": job_res["output_path"],
                    "qc_passed": qc.get("technical_validation_passed"),
                },
            )
        else:
            state.setdefault("failed_jobs", {})[plan["job_id"]] = job_res.get("error", "Unknown error")

    if outputs_for_sig:
        state.setdefault("completed_signatures", {})[sig] = {
            "timestamp": dt.datetime.now(dt.timezone.utc).isoformat(),
            "outputs": outputs_for_sig,
        }
    _save_batch_state(state_path, state)

    summary = {
        "status": "COMPLETED" if all(r.get("ok") for r in results) else "PARTIAL_OR_FAILED",
        "jobs_count": len(results),
        "results": results,
    }
    summary_path = export_dir / "Project_Files" / "latest_production_summary.json"
    summary_path.parent.mkdir(parents=True, exist_ok=True)
    summary_path.write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print(json.dumps(summary, indent=2))
    return 0 if summary["status"] == "COMPLETED" else 1


if __name__ == "__main__":
    sys.exit(main())
