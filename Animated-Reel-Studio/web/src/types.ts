export interface StylePalette {
  bg_primary: string;
  bg_secondary: string;
  accent_primary: string;
  accent_secondary: string;
  text_primary: string;
  text_muted: string;
}

export const STYLE_PALETTES: Record<string, StylePalette> = {
  CYBER_EXPLAINER: {
    bg_primary: "#070B19",
    bg_secondary: "#0F1B3D",
    accent_primary: "#00E5FF",
    accent_secondary: "#FFB300",
    text_primary: "#F8FAFC",
    text_muted: "#94A3B8",
  },
  COSMIC_SCIENCE: {
    bg_primary: "#04030D",
    bg_secondary: "#190B33",
    accent_primary: "#A855F7",
    accent_secondary: "#38BDF8",
    text_primary: "#F8FAFC",
    text_muted: "#CBD5E1",
  },
  FINANCE_CLEAN: {
    bg_primary: "#081412",
    bg_secondary: "#0F2924",
    accent_primary: "#10B981",
    accent_secondary: "#F59E0B",
    text_primary: "#ECFDF5",
    text_muted: "#A7F3D0",
  },
  MYSTERY_NOIR: {
    bg_primary: "#0A090C",
    bg_secondary: "#1E141B",
    accent_primary: "#F43F5E",
    accent_secondary: "#FBBF24",
    text_primary: "#F8FAFC",
    text_muted: "#9CA3AF",
  },
};

export interface TextOverlaySpec {
  heading: string;
  highlight_keyword: string;
  stat_value?: string;
  bullets?: string[];
}

export interface VisualBriefSpec {
  scene_id: string;
  motif: string;
  visual_kind: string;
  caption_keywords?: string[];
  visual_prompt?: string;
  background_signature?: string;
}

export interface VisualAssetSpec {
  scene_id: string;
  backdrop_path?: string;
  backdrop_rel_path?: string;
  motif?: string;
  visual_kind?: string;
  source?: string;
  license?: string;
  fallback_used?: boolean;
}

export interface ReelVisualIdentity {
  theme_id: string;
  style: string;
  category: string;
  palette: StylePalette;
  grid_language?: string;
}

export interface SceneSpec {
  scene_id: string;
  template: string;
  start_sec: number;
  end_sec: number;
  duration_sec: number;
  narration_text: string;
  visual_description: string;
  animation_type: string;
  camera_movement: string;
  background: string;
  main_objects: string[];
  object_movement: string;
  text_overlays: TextOverlaySpec;
  transition: "cut" | "crossfade" | "wipe_up" | "zoom_through";
  music_cue: string;
  sfx_cue: string;
  visual_brief?: VisualBriefSpec;
  visual_asset?: VisualAssetSpec;
}

export interface SubtitleWord {
  word: string;
  start: number;
  end: number;
}

export interface SubtitleCue {
  start: number;
  end: number;
  text: string;
  words: SubtitleWord[];
}

export type AnimatedReelProps = {
  project_id: string;
  topic: string;
  category: string;
  style: string;
  hook: string;
  ending_cta: string;
  estimated_duration_sec: number;
  reel_visual_identity?: ReelVisualIdentity;
  scenes: SceneSpec[];
  subtitles: SubtitleCue[];
  audio_file?: string;
};
