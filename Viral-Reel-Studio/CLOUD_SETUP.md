# Cloud-First Setup Guide (Google Colab Free + Google Drive)

Run **Viral-Reel-Studio** on Google Colab Free (**₹0 budget**) using Google Drive for persistent storage and `/content` for fast temporary rendering. Your local 8 GB Windows laptop pipeline remains intact as an offline fallback.

---

## 1. Google Drive Folder Structure

When Cell 2 of `notebooks/AI_Reel_Studio_Colab.ipynb` runs, it creates this layout under `MyDrive/Viral-Reel-Studio-Cloud/`:

```text
Viral-Reel-Studio-Cloud/
├── INBOX/                      # Drop raw videos, audio, images, and optional <clip>.txt scripts
├── JOBS/
│   ├── pending/                # Queued job JSON files waiting to run
│   ├── processing/             # Currently active job (checkpointed)
│   ├── completed/              # Finished jobs + output manifest
│   ├── failed/                 # Failed jobs + error messages + retry count
│   └── registry.json           # Fingerprint ledger preventing duplicate renders
├── OUTPUT/
│   ├── Final/                  # Finished 1080x1920 H.264 MP4 Reels
│   ├── Captions/               # Synchronized .ass and .srt subtitle files
│   ├── Reports/                # Technical QC reports (.json & .md) + job summaries
│   └── Logs/                   # Per-job execution logs
├── STYLE_REFERENCE/            # Optional Drive STYLE.md (overrides presets.yaml)
└── ASSETS/
    ├── Music/                  # Optional background music tracks (.mp3/.wav)
    └── Fonts/                  # Optional custom .ttf/.otf fonts
```

See [example_job.json](file:///d:/Antigravity_Video_Generator/Viral-Reel-Studio/Config/example_job.json) for the JSON schema stored inside `JOBS/`.

---

## 2. Manual One-Time Setup & Google Authorization

Because Google Colab requires interactive OAuth consent from your Google account:

1. **Initialize Git at the workspace root (`D:\Antigravity_Video_Generator`) and push to GitHub** (this root contains `.github/workflows/ci-linux.yml`, `notebooks/AI_Reel_Studio_Colab.ipynb`, and `Viral-Reel-Studio/`). *(Alternatively, zip `Viral-Reel-Studio/` as `Viral-Reel-Studio.zip` and upload it into `MyDrive/Viral-Reel-Studio-Cloud/`.)*
2. **Open `notebooks/AI_Reel_Studio_Colab.ipynb` in Google Colab**:
   - Upload the `.ipynb` to Google Colab or open it directly from GitHub (`File -> Open notebook -> GitHub`).
3. **Set Cell 1 (`1. Studio Configuration`)**:
   - Paste your `GITHUB_REPO_URL` (leave empty if using `Viral-Reel-Studio.zip` on Drive).
   - Choose `PRESET_OVERRIDE` (`AUTO` or a specific preset) and `WHISPER_MODEL` (`tiny` recommended for speed/memory).
4. **Run Cell 2 (`2. Mount Google Drive, Sync Project & Install Dependencies`)**:
   - Click **Connect to Google Drive** in the popup and approve Drive access.
   - Cell 2 verifies `ffmpeg`/`ffprobe`, installs Linux fonts (`fonts-dejavu-core`) and Python deps, and runs `setup.py`.

---

## 3. Daily Automated Workflow

1. Upload your raw footage into `MyDrive/Viral-Reel-Studio-Cloud/INBOX/`.
2. Open the Colab notebook and run **Cell 2** (if starting a fresh runtime) and **Cell 3 (`ONE-TRIGGER PROCESSOR`)**.
3. Wait for Cell 3 to process all pending jobs sequentially:
   - Downloads each job's input from Drive `INBOX/` to fast local Colab disk (`/content/vrs_work`).
   - Runs `run_pipeline.py` (analyzes media, transcribes with `faster-whisper`, cuts, grades, burns captions, mixes audio, renders `1080×1920` MP4, runs FFprobe QC).
   - Uploads finished MP4, `.ass`/`.srt`, QC reports, and logs to Drive `OUTPUT/`.
   - Cleans up `/content/vrs_work/<job_id>` to preserve Colab disk space.
4. Collect your finished Reels in `MyDrive/Viral-Reel-Studio-Cloud/OUTPUT/Final/`.

---

## 4. Colab Limits, Resumability & Safety

- **Not an always-on server**: Google Colab Free disconnects after idle timeouts or max session limits (~90 min idle / ~12 hr max).
- **Safe disconnection recovery**: If Colab disconnects mid-render, the active job remains in `JOBS/processing/`. Next time you run Cell 3 (`RECOVER_INTERRUPTED=True`), `drive_queue.py` automatically moves it back to `JOBS/pending/` (up to `max_retries: 2`) or finalizes it to `JOBS/completed/` if Drive upload had already completed.
- **Failed job retry**: Failed jobs are recorded in `JOBS/failed/` with error details and logs in `OUTPUT/Logs/`. To retry failed jobs safely without creating duplicate job IDs, set `RETRY_FAILED=True` in Cell 1 (or pass `--retry-failed` to `drive_queue.py`).
- **Incomplete upload protection**: Files ending in `.tmp`, `.part`, `.crdownload`, or whose size is still changing are skipped until upload finishes.
- **No rendering on Drive mount**: All FFmpeg reads/writes happen on `/content` local disk, avoiding Drive FUSE stalls and corruption.

---

## 5. Local Windows Fallback

Your local pipeline remains 100% functional without Drive/Colab:

```powershell
.\Viral-Reel-Studio\.venv\Scripts\python.exe Viral-Reel-Studio\scripts\run_pipeline.py
```

Or simply drop footage into `Viral-Reel-Studio/Raw_Footage/` and type `CREATE REEL` in Antigravity.
