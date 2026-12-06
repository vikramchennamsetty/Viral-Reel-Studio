# CREATE REEL — One-Trigger Autonomous Production Workflow

**Trigger Phrase**: `CREATE REEL`

When the user types `CREATE REEL` (with optional hints like preset name or `--tts`), execute the complete production pipeline below automatically without asking unnecessary questions.

## Automated Execution Sequence

1. **Run the Pipeline Orchestrator**:
   ```powershell
   .\Viral-Reel-Studio\.venv\Scripts\python.exe Viral-Reel-Studio\scripts\run_pipeline.py
   ```
   *(Pass `--preset <NAME>` if user specified a preset, `--tts` if user asked for AI voiceover, or `--force` if re-rendering existing inputs.)*

2. **What `run_pipeline.py` Executes Automatically**:
   - Inspects `Raw_Footage/` (`Videos/`, `Audio/`, `Images/`, `Scripts/`, `Topics/`).
   - If empty: exits cleanly with `NO_INPUTS` without overwriting previous exports.
   - If inputs match a previously completed signature: exits cleanly with `NOTHING_NEW` unless `--force` is given.
   - If only `Topics/` or `Scripts/` exist without visual media: exits with `MISSING_ESSENTIAL_ASSETS` and lists exact missing inputs (never fabricates footage).
   - Scans `Style_Reference/` (updating `Style_Reference/STYLE.md`) and resolves final style precedence (`STYLE.md` > `Style_Reference/STYLE.md` > `Config/presets.yaml`).
   - Analyzes media via FFprobe + FFmpeg scene/silence/volume detection + OpenCV frame inspection (`Export/Project_Files/latest_scan_media_metadata.json`).
   - Transcribes speech on CPU (`faster-whisper` `tiny` `int8`) with word timestamps (`Export/Project_Files/*_transcript.json`).
   - Infers content mode (`MOVIE_EDIT`, `TALKING_HEAD`, `FACELESS`, `MOTIVATIONAL`, `STORYTELLING`, `CINEMATIC`) and groups independent vs montage inputs safely.
   - Builds dialogue-safe edit plan (`Export/Project_Files/*_edit_plan.json`).
   - Generates safe-margin `.ass` and `.srt` captions (`Export/Captions/`).
   - Processes audio (cleanup, optional music from `Assets/Music/` with sidechain ducking, `-14 LUFS` loudnorm, anti-clipping limiter).
   - Renders `1080x1920` vertical MP4 (`H.264` + `AAC`) to `Export/Final/` and preview to `Export/Preview/`.
   - Runs technical QC (`quality_check.py`) and extracts 5 representative frames into `Export/Preview/<job_id>_qc_frames/`, writing `<job_id>_quality_report.json` and `.md`.

3. **Mandatory Visual Inspection by Antigravity**:
   - After `run_pipeline.py` finishes, read `Export/Project_Files/latest_production_summary.json`.
   - Use `read_file` to visually inspect at least 3 extracted QC frames (`Export/Preview/<job_id>_qc_frames/qc_frame_*.jpg`) to verify framing, color, contrast, and caption legibility/margins.
   - Never claim visual inspection passed without actually opening and inspecting the rendered frames.

4. **Pause Only When Necessary**:
   - Missing essential inputs (`MISSING_ESSENTIAL_ASSETS`).
   - Unrecoverable FFmpeg/dependency error.
   - Explicit request involving destructive operations or external publishing.

5. **Report Summary**:
   - Provide clickable links to the final MP4 in `Export/Final/`, captions in `Export/Captions/`, and quality report in `Export/Project_Files/`.
