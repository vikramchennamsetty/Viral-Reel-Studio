# SETUP Workflow — Viral-Reel-Studio

Run this workflow to inspect the machine, verify FFmpeg/FFprobe and Python dependencies, and confirm workspace readiness.

## Steps

1. Run the environment verification script using the project virtual environment:
   ```powershell
   .\Viral-Reel-Studio\.venv\Scripts\python.exe Viral-Reel-Studio\scripts\setup.py
   ```
2. Verify `status` is `"READY"` in `Viral-Reel-Studio/Export/Project_Files/environment_check.json`.
3. If `cv2` (`opencv-python-headless`) or another Python dependency is missing:
   ```powershell
   .\Viral-Reel-Studio\.venv\Scripts\python.exe -m pip install --no-cache-dir -r Viral-Reel-Studio\requirements.txt
   ```
4. Confirm FFmpeg and FFprobe are reachable on `PATH`.
5. Never modify `C:` cache directories; `.cache/` inside `Viral-Reel-Studio/` stores Whisper/HuggingFace models locally on `D:`.
