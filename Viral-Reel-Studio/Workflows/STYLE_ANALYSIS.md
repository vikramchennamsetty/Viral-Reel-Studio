# STYLE ANALYSIS Workflow

Use this workflow when you add reference videos or images into `Style_Reference/Reference_Videos/` or `Style_Reference/Reference_Images/`.

## Steps

1. Run the style analyzer:
   ```powershell
   .\Viral-Reel-Studio\.venv\Scripts\python.exe Viral-Reel-Studio\scripts\style_analyzer.py
   ```
2. Review the generated profile in `Viral-Reel-Studio/Style_Reference/STYLE.md`.
3. Note:
   - The analyzer extracts general editing traits only (average shot duration, cuts/min, motion intensity, brightness/saturation, letterboxing). It never copies watermarks, creator logos, or proprietary assets.
   - `Viral-Reel-Studio/STYLE.md` takes highest precedence when `override_preset: true`. To apply the analyzed style automatically, set `override_preset: false` in `Viral-Reel-Studio/STYLE.md` or copy the desired values into `Viral-Reel-Studio/STYLE.md`.
