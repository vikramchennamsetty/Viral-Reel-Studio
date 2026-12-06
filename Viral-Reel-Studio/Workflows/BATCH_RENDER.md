# BATCH RENDER Workflow — Multi-Job Sequential Production

Use this workflow when multiple independent source files are placed in `Raw_Footage/Videos/` and you want one finished Reel per source file.

## Behavior

- `run_pipeline.py` automatically detects multiple independent spoken or standalone video files (>= 15s or containing separate dialogue) and creates **separate jobs** (`<filename>_reel.mp4`) instead of combining unrelated footage.
- **8 GB RAM Protection**: Jobs render **strictly sequentially** (`max_concurrent_jobs: 1`, `ffmpeg_threads: 2`) so memory never overflows.
- **No Overwriting**: Unique output filenames are guaranteed; completed input hashes are recorded in `Export/Project_Files/batch_state.json` and `Export/Project_Files/jobs_history.csv`.
- **Resume / Re-run**: If a batch is interrupted, running `CREATE REEL` again skips already-completed sets or re-runs with `--force` to regenerate all outputs.
