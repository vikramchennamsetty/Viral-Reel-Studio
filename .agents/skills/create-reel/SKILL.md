---
name: create-reel
description: >-
  Execute the autonomous Viral-Reel-Studio production pipeline when the user types
  CREATE REEL, asks to build/render a vertical Reel/Short/TikTok, or requests batch rendering
  from Viral-Reel-Studio/Raw_Footage/.
---

# CREATE REEL Skill

Execute the one-trigger production pipeline defined in `Viral-Reel-Studio/Workflows/CREATE_REEL.md`.

## Procedure

1. Run the studio orchestrator:
   ```powershell
   .\Viral-Reel-Studio\.venv\Scripts\python.exe Viral-Reel-Studio\scripts\run_pipeline.py
   ```
   - Add `--preset <PRESET>` if the user specifies one (`CINEMATIC`, `FAST_PACED`, `MOVIE_EDIT`, `MOTIVATIONAL`, `STORYTELLING`, `MINIMAL`, `TALKING_HEAD`).
   - Add `--tts` only if the user asks for AI voiceover or script-only voice synthesis.
   - Add `--force` if the user asks to re-render previously exported inputs.

2. Check exit status and `Viral-Reel-Studio/Export/Project_Files/latest_production_summary.json`:
   - If `NO_INPUTS` or `MISSING_ESSENTIAL_ASSETS`, report the exact missing inputs clearly and stop.
   - If `NOTHING_NEW`, report existing outputs in `Viral-Reel-Studio/Export/Final/` without overwriting them.

3. For every completed job, inspect the QC report (`Export/Project_Files/<job_id>_quality_report.json`) and open at least 3 extracted QC preview frames (`Export/Preview/<job_id>_qc_frames/qc_frame_*.jpg`) via `read_file` to verify framing, contrast, and caption positioning before reporting completion.
