# AI Animated Reel Studio

An independent, **zero-cost-first** automated vertical animated Reel studio (`1080×1920`, `9:16`, `H.264 + AAC`, `30 FPS`, `60–90s`) built with **Remotion, React, TypeScript, Three.js, React Three Fiber, GSAP, Piper TTS, and FFmpeg**.

> Isolated completely from `Viral-Reel-Studio/`. All configs, Python venv, Node dependencies, Drive folders (`MyDrive/AI-Animated-Reel-Studio-Cloud/`), and outputs are independent.

## Core Capabilities

- **Content Planner**: Supports local **Ollama** models (`http://localhost:11434`), **user-provided scripts**, and a **deterministic category-aware template fallback** (8–12 scenes, non-uniform narration-derived durations, ~130–190 words).
- **Storyboard Schema**: Validated with JSON Schema + Pydantic (`app/storyboard/schema.py`).
- **Hybrid 2D + Procedural 3D Engine (`web/src/`)**:
  - 2D: Kinetic typography, animated SVG charts & counters, connected node diagrams, staggered icon infographics, animated SVG character illustration, parallax grid, particles, progress bar, synced subtitles.
  - 3D (`@remotion/three` + Three.js): Rotating hero torus-knot core, orbital planet + rings, floating tech cube cluster, rising 3D data pillars, noir monolith orbit.
- **Audio & Subtitles**: Offline **Piper TTS** (+ manual upload option), original CC0 procedural music + SFX (`assets/manifest.json`), FFmpeg sidechain ducking + `-14 LUFS` loudnorm + anti-clipping limiter, synchronized word/chunk subtitles (`.srt` + JSON + optional `faster-whisper` alignment).
- **Control Panel & Colab**: Lightweight FastAPI UI (`scripts/start_ui.py`) and Colab Free notebook (`notebooks/AI_Animated_Reel_Studio_Colab.ipynb`).

## Quick Local Run

```powershell
# 1. Check dependencies
.\Animated-Reel-Studio\.venv\Scripts\python.exe Animated-Reel-Studio\scripts\setup_check.py

# 2. Generate a full 60-90s animated Reel
.\Animated-Reel-Studio\.venv\Scripts\python.exe Animated-Reel-Studio\scripts\run_animated_reel.py --topic "Why AI agents will change software development" --duration 70

# 3. Or launch the lightweight local Web UI (http://127.0.0.1:8765)
.\Animated-Reel-Studio\.venv\Scripts\python.exe Animated-Reel-Studio\scripts\start_ui.py
```
