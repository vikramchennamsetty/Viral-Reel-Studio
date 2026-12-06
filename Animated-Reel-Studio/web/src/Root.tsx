import React from "react";
import { Composition } from "remotion";
import { AnimatedReel } from "./compositions/AnimatedReel";
import { AnimatedReelProps } from "./types";

const defaultProps: AnimatedReelProps = {
  project_id: "demo_preview",
  topic: "Why AI agents will change software development",
  category: "Technology and AI",
  style: "CYBER_EXPLAINER",
  hook: "AI agents are changing how software gets built.",
  ending_cta: "Follow for more visual breakdowns.",
  estimated_duration_sec: 15,
  scenes: [
    {
      scene_id: "scene_01",
      template: "hook_3d_hero",
      start_sec: 0,
      end_sec: 5,
      duration_sec: 5,
      narration_text: "AI agents are changing how software gets built.",
      visual_description: "3D rotating neural core",
      animation_type: "hybrid_3d",
      camera_movement: "3d_orbit_push_in",
      background: "cyber_grid",
      main_objects: ["core"],
      object_movement: "orbit",
      text_overlays: { heading: "AI Agents Shift Code", highlight_keyword: "AGENTS" },
      transition: "zoom_through",
      music_cue: "build",
      sfx_cue: "impact",
    },
    {
      scene_id: "scene_02",
      template: "chart_stats",
      start_sec: 5,
      end_sec: 10,
      duration_sec: 5,
      narration_text: "Feedback loops cut manual work by three x.",
      visual_description: "Animated growth chart",
      animation_type: "kinetic_2d",
      camera_movement: "subtle_zoom_in",
      background: "cyber_grid",
      main_objects: ["chart"],
      object_movement: "rise",
      text_overlays: { heading: "3x Faster Iteration", highlight_keyword: "3x", stat_value: "3x" },
      transition: "wipe_up",
      music_cue: "steady",
      sfx_cue: "notification",
    },
    {
      scene_id: "scene_03",
      template: "cta_outro",
      start_sec: 10,
      end_sec: 15,
      duration_sec: 5,
      narration_text: "Follow for more visual breakdowns.",
      visual_description: "Animated character CTA",
      animation_type: "kinetic_2d",
      camera_movement: "center_lock_pulse",
      background: "cyber_grid",
      main_objects: ["character"],
      object_movement: "wave",
      text_overlays: { heading: "Follow For More", highlight_keyword: "FOLLOW" },
      transition: "crossfade",
      music_cue: "steady",
      sfx_cue: "impact",
    },
  ],
  subtitles: [
    {
      start: 0,
      end: 5,
      text: "AI agents are changing how software gets built.",
      words: [
        { word: "AI", start: 0, end: 0.8 },
        { word: "agents", start: 0.8, end: 1.6 },
        { word: "are", start: 1.6, end: 2.2 },
        { word: "changing", start: 2.2, end: 3.1 },
        { word: "software.", start: 3.1, end: 5.0 },
      ],
    },
  ],
};

export const RemotionRoot: React.FC = () => {
  return (
    <Composition
      id="AnimatedReel"
      component={AnimatedReel}
      durationInFrames={450}
      fps={30}
      width={1080}
      height={1920}
      defaultProps={defaultProps}
      calculateMetadata={({ props }) => {
        const fps = 30;
        const sec = Math.max(5, Number((props as AnimatedReelProps).estimated_duration_sec || 15));
        return {
          durationInFrames: Math.ceil(sec * fps),
          fps,
          width: 1080,
          height: 1920,
        };
      }}
    />
  );
};
