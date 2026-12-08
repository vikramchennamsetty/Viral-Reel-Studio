# Automated Daily Production Architecture — Animated-Reel-Studio

## 1. Why GitHub Actions Instead of Unattended Colab Free

- **Google Colab Free** disconnects idle browser sessions, enforces strict runtime caps, provides no native cron trigger, and violates Terms/reliability expectations for unattended background jobs.
- **GitHub Actions (`ubuntu-latest`)** provides native cron scheduling (`30 12 * * *` = **18:00 IST / 12:30 UTC**), `workflow_dispatch` manual triggers, built-in concurrency locks, encrypted GitHub Secrets, and compatibility with FFmpeg, Piper TTS, Node 20, and Remotion `chrome-headless-shell` (`--no-sandbox` + `--gl swiftshader`).
- Colab remains supported for interactive runs via `notebooks/AI_Animated_Reel_Studio_Colab.ipynb`.

---

## 2. Scene-Aware Visual Pipeline

1. **Plan & Narration Timing**: `generate_plan_and_storyboard()` + Piper TTS + `align_storyboard_to_audio_duration()`.
2. **Subtitle Alignment**: `generate_synced_subtitles()` builds exact word/cue `[start, end]` timestamps.
3. **Scene Visual Brief & Synthesis (`app/visuals/scene_visuals.py`)**:
   - Maps exact overlapping subtitle cues to each `scene_id`.
   - Generates a consistent `reel_visual_identity` (shared palette & grid language across scenes in the same reel).
   - Selects a distinct semantic `motif` (`neural_network`, `code_loop`, `orbital_cosmos`, `gravity_waves`, `growth_chart`, `shield_guardrails`, `vault_mystery`, `clock_time`, `architecture_nodes`, `cta_beacon`) and builds a unique `visual_prompt`, `negative_prompt`, and `background_signature` per scene.
   - Resolves matching CC0 assets strictly by keyword/motif overlap (never silently substituting unrelated visuals) or synthesizes unique motif-aware vertical PNG backdrops locally with NumPy + Pillow.
   - On primary generation/retrieval failure, generates an explicit style-consistent fallback PNG and marks `fallback_used: true` + `fallback_reason`.
   - Saves `<project_id>_visual_manifest.json` and embeds `scene_visuals` + `reel_visual_identity` in `<project_id>_project.json`.
4. **Remotion Hybrid 2D/3D Render**: `remotion_renderer.py` stages scene images under `web/public/scene_assets/<project_id>/` during bundling/rendering and cleans them up immediately after rendering.

---

## 3. Daily Scheduler & Google Drive Sync

- **Topic Queue (`config/topic_queue.yaml`)**: Selects **2 distinct, enabled topics** per run (`enforce_production_duration` clamps to **60–90 seconds**), skipping any topic or fingerprint already recorded in `ARCHIVE/job_registry.json` or `INBOX/_jobs/`.
- **Drive Mirror (`app/queue/drive_sync.py`)**: Pulls `INBOX/`, `INBOX/_jobs/`, `ARCHIVE/`, and optional `ASSETS/`/`MUSIC/`/`SFX/` before running; pushes `OUTPUT/Final/*.mp4`, `OUTPUT/Projects/`, `OUTPUT/Preview/*_qc_frames/`, `OUTPUT/Reports/`, updated `_jobs/`, and `ARCHIVE/` back to Google Drive.
- **Failure Reporting**: Failed renders or QC failures mark the job `failed` in Drive `_jobs/` + `job_registry.json`, write `<job_id>_error.txt` in `OUTPUT/Reports/`, and exit non-zero so GitHub Actions surfaces the failure immediately.
- **Human Review Gate**: `publish_ready` remains `false` and `auto_publish` remains `false`. No automated publishing is performed.

---

## 4. Required GitHub Actions Secrets & Pre-Enablement Gate

Configure these secrets under **Repository Settings -> Secrets and variables -> Actions**:

| Secret Name | Required | Purpose |
| --- | --- | --- |
| `GDRIVE_ROOT_FOLDER_ID` | Yes (for Drive sync) | Drive folder ID of `MyDrive/AI-Animated-Reel-Studio-Cloud` |
| `GDRIVE_OAUTH_CLIENT_ID` | Yes (recommended OAuth2) | Google Cloud OAuth Desktop/Web client ID |
| `GDRIVE_OAUTH_CLIENT_SECRET` | Yes (recommended OAuth2) | Google Cloud OAuth client secret |
| `GDRIVE_OAUTH_REFRESH_TOKEN` | Yes (recommended OAuth2) | Long-lived Drive scope refresh token (`https://www.googleapis.com/auth/drive`) |
| `GDRIVE_SERVICE_ACCOUNT_JSON` | Alternative (Shared Drives only) | Service account JSON if uploading into a Google Workspace Shared Drive |

> [!IMPORTANT]
> Personal `@gmail.com` My Drive accounts do not grant storage quota to Google Service Accounts. Use **OAuth2 refresh token** secrets for personal My Drive, or a **Shared Drive** with `GDRIVE_SERVICE_ACCOUNT_JSON`.

### Enabling the 18:00 IST Daily Cron (Safety Gate)

Scheduling in `.github/workflows/daily-animated-reels.yml` is intentionally **disabled by default**. Enable it only after:
1. Running `workflow_dispatch` with `sync_drive: true` and `dry_run: true` passes `--check-drive-auth`.
2. Running `workflow_dispatch` with `sync_drive: true`, `dry_run: false`, `count: 1`, `smoke_duration: true` completes rendering + Drive upload + QC PASS.
3. Uncommenting `schedule: - cron: "30 12 * * *"` in `.github/workflows/daily-animated-reels.yml` and setting repository variable `ARS_ENABLE_DAILY_SCHEDULE` = `true`.

---

## 5. Actual Execution Costs

- **Software & Assets**: **₹0 / $0** (local Ollama/deterministic planner, MIT Piper TTS, CC0 procedural audio + local procedural Pillow/NumPy visuals, Remotion MIT/source-available rendering, FFmpeg). No paid LLM, TTS, or image APIs.
- **GitHub Actions Minutes**:
  - **Public repository**: **\$0** (unlimited standard `ubuntu-latest` minutes).
  - **Private repository on GitHub Free**: **2,000 free Linux minutes/month** (`\$0` within quota). Rendering 2 × 60–90s CPU SwiftShader reels (~8–15 min/day ≈ 240–450 min/month) fits cleanly inside the 2,000-minute monthly allowance (~12%–23% of quota).
