"""End-to-end Animated-Reel-Studio production pipeline orchestrator."""

from __future__ import annotations

import datetime as dt
import json
from pathlib import Path
from typing import Any, Callable

from app.audio.mixer import mix_reel_audio
from app.audio.subtitles import generate_synced_subtitles
from app.audio.tts import generate_narration_audio
from app.common import OUTPUT_DIR, TEMP_DIR, get_logger, load_settings
from app.planner.planner import align_storyboard_to_audio_duration, generate_plan_and_storyboard
from app.quality_control.qc import run_quality_control
from app.renderer.remotion_renderer import render_animated_reel
from app.storyboard.schema import save_storyboard
from app.visuals.scene_visuals import generate_scene_visuals

logger = get_logger("pipeline")


def run_animated_reel_project(
    topic: str,
    project_id: str | None = None,
    custom_script: str | None = None,
    category: str | None = None,
    style: str | None = None,
    voice: str | None = None,
    music_mood: str | None = None,
    target_duration_sec: float = 70.0,
    manual_voiceover_path: Path | None = None,
    custom_music_path: Path | None = None,
    output_root: Path | None = None,
    prefer_ollama: bool = True,
    overwrite: bool = False,
    on_stage: Callable[[str, dict[str, Any]], None] | None = None,
) -> dict[str, Any]:
    """Execute planning -> storyboard -> TTS -> subtitles -> audio mix -> Remotion render -> QC."""
    pid = project_id or f"anim_{dt.datetime.now(dt.timezone.utc).strftime('%Y%m%d_%H%M%S')}"
    out_base = (output_root or OUTPUT_DIR).resolve()
    proj_dir = out_base / "Projects" / pid
    proj_dir.mkdir(parents=True, exist_ok=True)
    job_tmp = TEMP_DIR / pid
    job_tmp.mkdir(parents=True, exist_ok=True)

    def _notify(stage: str, extra: dict[str, Any] | None = None) -> None:
        if on_stage:
            on_stage(stage, extra or {})

    # Stage 1: Planning & Storyboard
    _notify("planning")
    storyboard = generate_plan_and_storyboard(
        topic=topic,
        project_id=pid,
        custom_script=custom_script,
        category=category,
        style=style,
        music_mood=music_mood,
        target_duration_sec=target_duration_sec,
        prefer_ollama=prefer_ollama,
    )
    sb_path = save_storyboard(storyboard, proj_dir / f"{pid}_storyboard.json")
    _notify("storyboard_ready", {"storyboard_path": str(sb_path)})

    # Stage 2: Voice Narration (Piper TTS or Manual Upload) & Audio Alignment
    _notify("generating_audio")
    voice_wav = job_tmp / f"{pid}_voice.wav"
    tts_res = generate_narration_audio(
        text=storyboard["narration_script"],
        out_wav=voice_wav,
        voice=voice,
        manual_voiceover_path=manual_voiceover_path,
    )
    if not tts_res.get("ok"):
        raise RuntimeError(f"TTS failed: {tts_res.get('error')} | {tts_res.get('hint', '')}")

    voice_dur = float(tts_res["duration_sec"])
    storyboard = align_storyboard_to_audio_duration(storyboard, actual_audio_duration=voice_dur)
    save_storyboard(storyboard, sb_path)

    # Stage 3: Subtitles + Scene-Aware Visual Generation + Audio Mixing
    subtitles_info = generate_synced_subtitles(
        storyboard=storyboard,
        voice_wav=voice_wav,
        out_dir=proj_dir,
        project_id=pid,
    )
    _notify("generating_visuals")
    visual_info = generate_scene_visuals(
        storyboard=storyboard,
        subtitles_info=subtitles_info,
        out_dir=proj_dir,
        project_id=pid,
    )
    save_storyboard(storyboard, sb_path)

    mixed_wav = job_tmp / f"{pid}_mixed.wav"
    mix_res = mix_reel_audio(
        storyboard=storyboard,
        voice_wav=voice_wav,
        out_wav=mixed_wav,
        custom_music_path=custom_music_path,
    )
    if not mix_res.get("ok"):
        raise RuntimeError(f"Audio mixing failed: {mix_res.get('error')}")

    # Stage 4: Remotion Hybrid 2D/3D Render + FFmpeg Mux
    _notify("rendering")
    render_res = render_animated_reel(
        project_id=pid,
        storyboard=storyboard,
        subtitles_info=subtitles_info,
        mixed_wav=mixed_wav,
        output_dir=out_base / "Final",
        overwrite=overwrite,
    )
    if not render_res.get("ok"):
        raise RuntimeError(f"Rendering failed: {render_res.get('error')}")

    out_mp4 = Path(render_res["output_mp4"])

    # Stage 5: Automated Technical Quality Control & Preview Frames
    _notify("quality_check")
    min_dur_bound = 10.0 if target_duration_sec < 45.0 else float(load_settings().get("video", {}).get("target_min_duration_sec", 60.0)) - 3.0
    qc_report = run_quality_control(
        project_id=pid,
        mp4_path=out_mp4,
        storyboard=storyboard,
        subtitles_info=subtitles_info,
        mixer_info=mix_res,
        voice_duration_sec=voice_dur,
        min_duration_override=min_dur_bound,
        reports_dir=out_base / "Reports",
        preview_dir=out_base / "Preview",
        visual_info=visual_info,
    )

    manifest = {
        "project_id": pid,
        "topic": storyboard["topic"],
        "category": storyboard["category"],
        "style": storyboard["style"],
        "provider_used": storyboard["provider_used"],
        "tts_provider": tts_res.get("provider"),
        "voice_model": tts_res.get("voice_model"),
        "storyboard_path": str(sb_path),
        "visual_manifest_path": visual_info.get("manifest_path"),
        "reel_visual_identity": visual_info.get("reel_visual_identity"),
        "visual_summary": {
            "scene_count": len(visual_info.get("scenes", [])),
            "unique_prompt_count": visual_info.get("unique_prompt_count", 0),
            "unique_background_count": visual_info.get("unique_background_count", 0),
            "fallback_count": visual_info.get("fallback_count", 0),
        },
        "scene_visuals": visual_info.get("scenes", []),
        "subtitles_srt": subtitles_info.get("srt_path"),
        "output_mp4": str(out_mp4),
        "qc_report_path": str(out_base / "Reports" / f"{pid}_qc_report.json"),
        "qc_status": qc_report.get("automated_technical_status"),
        "human_visual_review_status": qc_report.get("human_visual_review_status"),
        "preview_frames": qc_report.get("preview_frames", []),
    }
    (proj_dir / f"{pid}_project.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    return {
        "ok": qc_report.get("automated_technical_status") == "PASS",
        "manifest": manifest,
        "storyboard": storyboard,
        "visual_info": visual_info,
        "qc_report": qc_report,
    }
