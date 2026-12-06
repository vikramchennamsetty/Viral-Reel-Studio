# Viral-Reel-Studio — Cloud-First & Local Autonomous Reel Studio

A **₹0 budget**, cross-platform (Google Colab Free + Windows/Linux) automated vertical video editing studio for **Instagram Reels**, **YouTube Shorts**, and **TikTok** (`1080×1920`, `9:16`, `MP4 H.264 + AAC`).

---

## Mode 1: Cloud-First Processing (Google Colab Free + Google Drive) — Recommended

Offload FFmpeg rendering and Whisper transcription from your 8 GB laptop to Google Colab Free:

1. Upload raw media to Google Drive: `MyDrive/Viral-Reel-Studio-Cloud/INBOX/`.
2. Open [AI_Reel_Studio_Colab.ipynb](file:///d:/Antigravity_Video_Generator/notebooks/AI_Reel_Studio_Colab.ipynb) in Google Colab.
3. Run **Cell 2** (Mount Drive + Setup) and **Cell 3** (One-Trigger Queue Processor).
4. Collect finished MP4s, captions, and QC reports from `MyDrive/Viral-Reel-Studio-Cloud/OUTPUT/`.

See [CLOUD_SETUP.md](file:///d:/Antigravity_Video_Generator/Viral-Reel-Studio/CLOUD_SETUP.md) for Drive layout, job JSON schema, resumable recovery, and GitHub setup.

---

## Mode 2: Local Laptop Fallback (`CREATE REEL`)

1. Put raw videos, audio, images, or scripts into `Viral-Reel-Studio/Raw_Footage/`.
2. *(Optional)* Add style references into `Viral-Reel-Studio/Style_Reference/Reference_Videos/` or edit `Viral-Reel-Studio/STYLE.md`.
3. Open `d:\Antigravity_Video_Generator` in Antigravity.
4. Type **`CREATE REEL`**.
5. Find finished videos in `Viral-Reel-Studio/Export/Final/`.

CLI fallback:
```powershell
.\Viral-Reel-Studio\.venv\Scripts\python.exe Viral-Reel-Studio\scripts\run_pipeline.py
```

---

## Architecture & Portability

- **Environment Overrides**: `VRS_STUDIO_ROOT`, `VRS_DATA_DIR`, `VRS_RAW_DIR`, `VRS_EXPORT_DIR`, `VRS_TEMP_DIR`, `VRS_CACHE_DIR`, `VRS_ASSETS_DIR`, `VRS_FFMPEG_BIN`, `VRS_FFPROBE_BIN`, `VRS_WHISPER_MODEL`, `VRS_WHISPER_DEVICE` (`auto`|`cpu`|`cuda`), `VRS_FFMPEG_THREADS`.
- **Cross-Platform Font Resolution**: Automatically resolves `Assets/Fonts/`, Windows `Fonts`, or Linux `/usr/share/fonts/truetype/dejavu|liberation/` without failing on OS-specific paths.
- **Key Files**:
  - [MIGRATION_AUDIT.md](file:///d:/Antigravity_Video_Generator/Viral-Reel-Studio/MIGRATION_AUDIT.md) — Phase 1 portability audit.
  - [drive_queue.py](file:///d:/Antigravity_Video_Generator/Viral-Reel-Studio/scripts/drive_queue.py) — Google Drive JSON queue manager (`pending`, `processing`, `completed`, `failed`, checkpoints, duplicate & incomplete-upload protection, interrupted-job recovery).
  - [example_job.json](file:///d:/Antigravity_Video_Generator/Viral-Reel-Studio/Config/example_job.json) — Reference job manifest.
  - [ci-linux.yml](file:///d:/Antigravity_Video_Generator/.github/workflows/ci-linux.yml) — Automated Ubuntu Linux CI workflow.
