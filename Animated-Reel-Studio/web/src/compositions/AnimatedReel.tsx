import React from "react";
import { AbsoluteFill, Audio, Sequence, staticFile, useVideoConfig } from "remotion";
import { BackgroundLayer } from "../components/BackgroundLayer";
import { ProgressBar } from "../components/ProgressBar";
import { SyncedSubtitles } from "../captions/SyncedSubtitles";
import { SceneRenderer } from "../scenes/SceneRenderer";
import { AnimatedReelProps, STYLE_PALETTES } from "../types";

export const AnimatedReel: React.FC<AnimatedReelProps> = ({
  category,
  style,
  reel_visual_identity,
  scenes,
  subtitles,
  audio_file,
}) => {
  const { fps } = useVideoConfig();
  const palette = reel_visual_identity?.palette || STYLE_PALETTES[style] || STYLE_PALETTES.CYBER_EXPLAINER;

  return (
    <AbsoluteFill
      style={{
        fontFamily: "Inter, Segoe UI, DejaVu Sans, system-ui, sans-serif",
        backgroundColor: palette.bg_primary,
        color: palette.text_primary,
      }}
    >
      {audio_file ? <Audio src={staticFile(audio_file)} /> : null}

      {scenes.map((scene, idx) => {
        const fromFrame = Math.round(scene.start_sec * fps);
        const durFrames = Math.max(15, Math.round(scene.duration_sec * fps));
        return (
          <Sequence key={scene.scene_id} from={fromFrame} durationInFrames={durFrames}>
            <BackgroundLayer palette={palette} sceneIndex={idx} scene={scene} />
            <ProgressBar
              palette={palette}
              category={category}
              sceneNumber={idx + 1}
              totalScenes={scenes.length}
            />
            <SceneRenderer scene={scene} palette={palette} isFirst={idx === 0} />
          </Sequence>
        );
      })}

      <SyncedSubtitles subtitles={subtitles} palette={palette} />
    </AbsoluteFill>
  );
};
