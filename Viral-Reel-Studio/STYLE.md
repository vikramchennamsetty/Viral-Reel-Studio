# Viral-Reel-Studio Active Style Profile

> **Precedence Rule**: This file (`Viral-Reel-Studio/STYLE.md`) is the highest-priority style configuration. Manual edits here override `Style_Reference/STYLE.md` and `Config/presets.yaml`.

```yaml
style_profile:
  name: "CINEMATIC_DEFAULT"
  base_preset: "CINEMATIC"
  source: "default_cinematic_profile"
  override_preset: true

  pacing:
    avg_shot_duration_sec: 3.0
    min_shot_duration_sec: 1.4
    max_shot_duration_sec: 5.5
    target_duration_sec: 30.0
    ending_style: "clean_resolve_fade"

  hook:
    style: "strong_dialogue_or_visual"
    hook_duration_sec: 3.0
    title_overlay: false
    opening_zoom: 1.05

  motion:
    zoom_intensity: 0.06
    punch_in_probability: 0.25
    camera_movement: "subtle_push_in"
    transition_type: "cut"
    transition_duration_sec: 0.25

  captions:
    enabled: true
    position: "bottom_safe"
    alignment: 2
    margin_v: 310
    font_name: "Segoe UI"
    font_file: "C:/Windows/Fonts/segoeuib.ttf"
    font_size: 62
    primary_color: "&H00FFFFFF"
    highlight_color: "&H0000D7FF"
    outline_color: "&H00000000"
    outline: 3.5
    shadow: 1.5
    word_highlight: true
    animation: "pop"

  color_grading:
    contrast: 1.07
    saturation: 1.08
    brightness: 0.01
    gamma: 0.98
    vignette: true
    letterbox: false

  audio:
    music_intensity: 0.22
    sfx_enabled: true
    duck_music_under_dialogue: true
```

## Editing Characteristics Summary

- **Editing Rhythm**: Intentional 2.5–3.5s cuts anchored to speech phrases or visual beats; avoids jarring micro-cuts unless `FAST_PACED` is chosen.
- **Opening Hook**: Leads with the highest-energy visual or strongest opening statement in the first 3 seconds.
- **Captions**: Bold, high-contrast white text with warm gold keyword emphasis positioned inside the vertical 9:16 safe zone (`margin_v: 310` keeps text above Reels/Shorts UI overlays).
- **Motion & Framing**: Subtle 6% smooth push-in zoom and occasional punch-ins on emphasis without artificial camera shake.
- **Audio & Color**: Natural skin tones, gentle filmic contrast (`1.07`), clean dialogue normalization (`-14 LUFS`), and music automatically ducked underneath speech.
