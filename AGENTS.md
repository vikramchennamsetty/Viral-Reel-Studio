# Antigravity Workspace Instructions — Viral-Reel-Studio

This repository contains **Viral-Reel-Studio**, a local autonomous vertical video production studio located in `Viral-Reel-Studio/`.

## One-Trigger Production Rule (`CREATE REEL`)

Whenever the user sends **`CREATE REEL`** (or asks to produce/render reels from `Raw_Footage/`):

1. Follow `Viral-Reel-Studio/Workflows/CREATE_REEL.md` end-to-end without asking repetitive setup questions.
2. Execute the pipeline using the project's virtual environment Python on `D:`:
   ```powershell
   .\Viral-Reel-Studio\.venv\Scripts\python.exe Viral-Reel-Studio\scripts\run_pipeline.py
   ```
3. After execution, inspect `Viral-Reel-Studio/Export/Project_Files/latest_production_summary.json` and open extracted QC frames in `Viral-Reel-Studio/Export/Preview/*_qc_frames/` with `read_file` to perform genuine visual inspection before reporting success.
4. Never overwrite original files in `Raw_Footage/`, never fabricate footage for topic-only inputs, never publish externally without explicit user approval, and never claim visual inspection passed if only technical QC ran.

## Other Built-In Studio Commands

- **`STYLE ANALYSIS`**: Run `.\Viral-Reel-Studio\.venv\Scripts\python.exe Viral-Reel-Studio\scripts\style_analyzer.py` per `Viral-Reel-Studio/Workflows/STYLE_ANALYSIS.md`.
- **`SETUP CHECK`**: Run `.\Viral-Reel-Studio\.venv\Scripts\python.exe Viral-Reel-Studio\scripts\setup.py` per `Viral-Reel-Studio/Workflows/SETUP.md`.
- **`BATCH RENDER`**: Handled automatically by `run_pipeline.py` sequentially (1 concurrent job) per `Viral-Reel-Studio/Workflows/BATCH_RENDER.md`.

## Environment Constraints

- Keep all caches (`HF_HOME`, `TORCH_HOME`, `.venv`) on `D:` inside `Viral-Reel-Studio/.cache` and `Viral-Reel-Studio/.venv` (avoid filling `C:`).
- Maintain sequential, low-RAM FFmpeg settings (`threads <= 2`, `preset: veryfast`) optimized for an 8 GB RAM CPU-only machine.
