# Cloud-First Setup Guide — Animated-Reel-Studio

Run **Animated-Reel-Studio** on **Google Colab Free (₹0 budget)** using **Google Drive** for persistent storage and `/content` for fast temporary Remotion + FFmpeg rendering.

---

## 1. Isolated Google Drive Folder Structure

Create/mount under `MyDrive/AI-Animated-Reel-Studio-Cloud/` (completely separate from `Viral-Reel-Studio`):

```text
AI-Animated-Reel-Studio-Cloud/
├── INBOX/                  # Drop topic .txt/.md/.json files here
│   └── _jobs/              # JSON job queue manifests (pending -> ... -> completed/failed)
├── OUTPUT/
│   ├── Final/              # Final 1080x1920 H.264 MP4 Reels
│   ├── Projects/           # Per-job storyboards, subtitles (.srt/.json), project manifests
│   └── Reports/            # Technical QC reports (.json/.md) & error logs
├── ASSETS/                 # Optional custom assets
├── MUSIC/                  # Optional licensed music tracks
├── SFX/                    # Optional licensed sound effects
└── ARCHIVE/                # Job registry & archived completed manifests
```

---

## 2. Google Colab Setup & Private GitHub Authentication

1. Push the repository to your private GitHub repo.
2. In Google Colab, open `Animated-Reel-Studio/notebooks/AI_Animated_Reel_Studio_Colab.ipynb`.
3. If your GitHub repo is **private**, open **Colab Secrets** (key icon in the left sidebar) and add a secret named `GITHUB_TOKEN` with a fine-grained read-only Personal Access Token. Never paste tokens into notebook cells.
4. Set `GITHUB_REPO_URL` in **Cell 1** (and optionally enter `NEW_TOPIC` or upload `.txt`/`.json` topic files into Drive `INBOX/`).
5. Run **Cell 2** to mount Google Drive, install FFmpeg + headless Chrome shared libraries + Node + Python deps, download Remotion's **Chrome Headless Shell** via `scripts/install_remotion_browser.py` (`@remotion/renderer` `ensureBrowser()`), download the MIT-licensed `en_US-lessac-medium` Piper voice, and verify headless browser launch via `setup_check.py`.
6. Run **Cell 3** to generate scripts, storyboards, narration, audio mix, Remotion 2D+3D renders, and QC reports sequentially.
7. Run **Cell 4** to inspect the latest QC report and clean `/content/ars_work`.

---

## 3. Colab Browser Architecture & Failed Job Retry

- **No Ubuntu `chromium-browser` Snap stub**: Google Colab runs in an Ubuntu container without `snapd`, so `/usr/bin/chromium-browser` fails with `requires the chromium snap to be installed`. Cell 2 explicitly skips `chromium-browser`, installs headless Chrome shared libraries, installs Remotion's `chrome-headless-shell` into `node_modules/.remotion/`, and verifies headless execution (`--headless --no-sandbox --dump-dom about:blank`) before rendering.
- **Explicit Override**: You can point `ARS_BROWSER_EXECUTABLE` to a custom verified Chrome/Chromium binary if needed; Snap stubs and non-executable paths are rejected automatically.
- **Retrying a Failed Job Without Duplicates**: If a previous run failed (for example `How_artificial_intelligence_20261207_153520_b962b8`), leave `NEW_TOPIC` blank (or unchanged—fingerprint deduplication blocks duplicates) and set **`RETRY_FAILED = True`** in **Cell 1**, then run **Cell 3**. `retry_failed_jobs()` resets the existing job manifest in `INBOX/_jobs/` back to `pending` and re-runs it under its original `job_id`.

---

## 4. Colab Free Expectations

- Sessions are **not** always-on servers and free GPUs are not guaranteed.
- Rendering defaults to sequential `concurrency=1` and CPU SwiftShader (`gl=swiftshader` on Linux) when no GPU is attached.
- Interrupted jobs in `planning`, `storyboard_ready`, `generating_audio`, `rendering`, or `quality_check` are automatically recovered back to `pending` on the next run (up to `max_retries=2`).
