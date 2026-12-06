# Phase 1 Migration Audit Report — Local Windows to Cloud-First (Colab Free)

## Summary

The original `Viral-Reel-Studio` pipeline ran cleanly on Windows 11 (`8 GB RAM`, CPU-only), passing `pytest` and synthetic end-to-end rendering. Auditing all modules (`scripts/*.py`, `Config/*.yaml`, `STYLE.md`, `requirements.txt`) identified six portability gaps that needed refactoring for Linux / Google Colab Free execution while preserving the local Windows pipeline as a fallback.

## Findings & Resolutions

| Area | Original Assumption | Risk on Linux / Google Colab | Portable Resolution |
| :--- | :--- | :--- | :--- |
| **Font Paths** | `presets.yaml`, `STYLE.md`, and `edit_video.py` referenced `C:/Windows/Fonts/*.ttf` (`Segoe UI`, `Impact`, `Georgia`, `Arial`, `Calibri`). | `drawtext` fails on missing Windows font file; `libass` may miss Windows font families on minimal Ubuntu/Colab. | Added `resolve_font_path()` and `resolve_caption_font_name()` in `common.py` searching `Assets/Fonts/`, Windows fonts, and Linux fonts (`DejaVuSans-Bold.ttf`, `LiberationSans-Bold.ttf`), omitting `fontfile` cleanly if none found. |
| **Project / Data / Temp Roots** | `STUDIO_ROOT` was fixed to `Path(__file__).resolve().parent.parent`; `.cache` inside repo stored all temp WAV/MP3s and HF models. | In Colab, code lives in `/content/repo`, temp renders belong on fast local `/content/work`, and persistent jobs live on Google Drive (`/content/drive/...`). | Added `VRS_STUDIO_ROOT`, `VRS_DATA_DIR`, `VRS_RAW_DIR`, `VRS_EXPORT_DIR`, `VRS_CACHE_DIR`, and `VRS_TEMP_DIR` environment & CLI overrides in `common.py` and `run_pipeline.py`. |
| **FFmpeg / FFprobe Discovery** | Bare `"ffmpeg"` and `"ffprobe"` strings scattered across modules. | Harder to swap custom binaries or detect missing packages cleanly before mid-pipeline failure. | Added `get_ffmpeg_bin()` and `get_ffprobe_bin()` supporting `VRS_FFMPEG_BIN` / `VRS_FFPROBE_BIN` + `shutil.which()`. |
| **Whisper CPU / GPU Selection** | `transcribe.py` read static `device: "cpu"` and `compute_type: "int8"` from `settings.yaml`. | Cannot automatically leverage Colab T4 GPU when allocated, nor adapt cleanly via env vars. | Added `resolve_whisper_runtime()` checking `VRS_WHISPER_DEVICE` / `settings.yaml` `"auto"` + `torch.cuda.is_available()`, falling back safely to CPU `int8` `tiny`. |
| **Filtergraph ASS Path Escaping** | `to_ffmpeg_rel_path()` assumed `ass_path` lived inside `STUDIO_ROOT`. | When `VRS_EXPORT_DIR` points to `/content/work/...` outside repo root, absolute path escaping differs between Windows (`D\:`) and Linux. | Updated `to_ffmpeg_filter_path()` to handle relative paths when inside cwd and POSIX-escaped absolute paths on both Windows and Linux. |
| **Settings & TTS Resilience** | `settings.yaml` listed `py -3.13`; `edge-tts` threw HTTP `403` in live test. | `py` launcher does not exist on Linux; single TTS provider can fail intermittently. | Made `preferred_python` informational only (`sys.executable` used in code); kept `edge-tts` -> `gTTS` fallback in `transcribe.py`. |
