"""Build FFmpeg filtergraph script for vertical 9:16 framing, motion, grading, overlays, and captions."""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import (  # noqa: E402
    DATA_ROOT,
    ffprobe_inspect,
    get_export_dir,
    get_logger,
    load_settings,
    resolve_font_path,
    to_ffmpeg_rel_path,
)

logger = get_logger("edit_video")


def _escape_drawtext(text: str) -> str:
    return (
        text.replace("\\", "\\\\")
        .replace(":", "\\:")
        .replace("'", "\\'")
        .replace("%", "\\%")
    )


def build_video_filtergraph(
    job_id: str,
    edit_plan: dict[str, Any],
    caption_info: dict[str, Any],
    target_fps: int,
) -> dict[str, Any]:
    """Generate a low-RAM FFmpeg filter_complex script and input list for video assembly."""
    settings = load_settings()
    out_cfg = settings.get("output", {})
    w_out = int(out_cfg.get("width", 1080))
    h_out = int(out_cfg.get("height", 1920))

    clips = edit_plan.get("clips", [])
    style = edit_plan.get("style", {})
    grade = style.get("color_grade", {})
    letterbox = bool(style.get("letterbox", False))
    transition_type = str(style.get("transition_type", "cut"))
    hook_overlay = bool(style.get("hook_title_overlay", False)) and bool(edit_plan.get("hook_text"))

    input_args: list[str] = []
    filter_lines: list[str] = []
    v_labels: list[str] = []

    probe_cache: dict[str, dict[str, Any]] = {}
    for idx, clip in enumerate(clips):
        c_path = Path(clip["path"])
        if str(c_path) not in probe_cache:
            probe_cache[str(c_path)] = ffprobe_inspect(c_path)
        probe = probe_cache[str(c_path)]
        src_w = probe.get("width", 1080) or 1080
        src_h = probe.get("height", 1920) or 1920
        src_aspect = src_w / max(1, src_h)

        dur = max(0.3, float(clip["duration"]))
        if clip["source_type"] == "image":
            input_args.extend(["-loop", "1", "-t", f"{dur:.3f}", "-i", str(c_path)])
            base_chain = f"[{idx}:v]fps={target_fps},setpts=PTS-STARTPTS"
        else:
            start_t = float(clip["start"])
            input_args.extend(["-ss", f"{start_t:.3f}", "-t", f"{dur:.3f}", "-i", str(c_path)])
            base_chain = f"[{idx}:v]setpts=PTS-STARTPTS,fps={target_fps}"

        zoom_amt = min(0.14, max(0.0, float(clip.get("zoom_intensity", 0.05))))
        motion = clip.get("motion", "push_in")

        if letterbox and src_aspect >= 1.5:
            # True letterbox framing for widescreen movie clips
            frame_chain = (
                f"{base_chain},"
                f"scale={w_out}:-2:flags=lanczos,"
                f"pad={w_out}:{h_out}:(ow-iw)/2:(oh-ih)/2:color=black,"
                f"setsar=1"
            )
        else:
            # Scale slightly larger (1 + zoom_amt) and apply smooth dynamic crop (low RAM, zero jitter)
            overscan = 1.0 + max(0.04, zoom_amt)
            ov_w = int((w_out * overscan) // 2 * 2)
            ov_h = int((h_out * overscan) // 2 * 2)
            scale_fill = (
                f"scale='if(gt(a,{w_out}/{h_out}),-2,{ov_w})':'if(gt(a,{w_out}/{h_out}),{ov_h},-2)':flags=lanczos,"
                f"crop={ov_w}:{ov_h}:(iw-{ov_w})/2:(ih-{ov_h})/2"
            )
            if motion == "punch_in":
                # Quick punch-in zoom crop at start of clip
                frame_chain = (
                    f"{base_chain},{scale_fill},"
                    f"crop={w_out}:{h_out}:(iw-{w_out})/2:(ih-{h_out})/2,"
                    f"setsar=1"
                )
            elif motion == "pull_out":
                frame_chain = (
                    f"{base_chain},{scale_fill},"
                    f"crop={w_out}:{h_out}:'((iw-{w_out})/2)*(t/{dur:.3f})':'((ih-{h_out})/2)*(t/{dur:.3f})',"
                    f"setsar=1"
                )
            else:
                # Subtle push-in panning toward center
                frame_chain = (
                    f"{base_chain},{scale_fill},"
                    f"crop={w_out}:{h_out}:'((iw-{w_out})/2)*(1-t/{dur:.3f})':'((ih-{h_out})/2)*(1-t/{dur:.3f})',"
                    f"setsar=1"
                )

        if transition_type == "fade" and idx > 0:
            frame_chain += ",fade=t=in:st=0:d=0.18"

        lbl = f"v{idx}"
        filter_lines.append(f"{frame_chain}[{lbl}]")
        v_labels.append(f"[{lbl}]")

    # Concatenate all processed video clips
    concat_in = "".join(v_labels)
    filter_lines.append(f"{concat_in}concat=n={len(v_labels)}:v=1:a=0[v_cat]")

    # Apply color grading & optional vignette
    contrast = float(grade.get("contrast", 1.06))
    saturation = float(grade.get("saturation", 1.06))
    brightness = float(grade.get("brightness", 0.0))
    gamma = float(grade.get("gamma", 0.98))
    post_filters = [f"eq=contrast={contrast:.2f}:saturation={saturation:.2f}:brightness={brightness:.2f}:gamma={gamma:.2f}"]

    if grade.get("vignette", False):
        post_filters.append("vignette=angle=PI/6")

    if hook_overlay:
        hook_txt = _escape_drawtext(edit_plan["hook_text"])
        configured_font = style.get("caption_style", {}).get("font_file")
        resolved_font = resolve_font_path(str(configured_font) if configured_font else None)
        font_arg = f"fontfile='{resolved_font.as_posix().replace(':', chr(92) + ':')}':" if resolved_font else ""
        post_filters.append(
            f"drawtext={font_arg}text='{hook_txt}':"
            f"fontcolor=white:fontsize=52:borderw=3:bordercolor=black:"
            f"box=1:boxcolor=black@0.45:boxborderw=14:"
            f"x=(w-text_w)/2:y=220:enable='between(t,0.1,2.6)'"
        )

    if caption_info.get("enabled") and caption_info.get("ass_path"):
        ass_rel = to_ffmpeg_rel_path(Path(caption_info["ass_path"]), base_dir=DATA_ROOT)
        post_filters.append(f"ass='{ass_rel}'")

    post_filters.append("format=yuv420p")
    filter_lines.append(f"[v_cat]{','.join(post_filters)}[v_out]")

    fg_path = get_export_dir() / "Project_Files" / f"{job_id}_video_filtergraph.txt"
    fg_path.parent.mkdir(parents=True, exist_ok=True)
    fg_path.write_text(";\n".join(filter_lines), encoding="utf-8")

    return {
        "input_args": input_args,
        "filter_script": fg_path,
        "output_label": "[v_out]",
    }
