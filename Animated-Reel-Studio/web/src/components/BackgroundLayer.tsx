import React from "react";
import { AbsoluteFill, Img, interpolate, staticFile, useCurrentFrame, useVideoConfig } from "remotion";
import { SceneSpec, StylePalette } from "../types";

export const BackgroundLayer: React.FC<{
  palette: StylePalette;
  sceneIndex: number;
  scene?: SceneSpec;
}> = ({ palette, sceneIndex, scene }) => {
  const frame = useCurrentFrame();
  const { fps, durationInFrames } = useVideoConfig();
  const t = frame / fps;

  // Parallax grid shift + radial orb motion
  const gridOffsetY = (t * 28 + sceneIndex * 40) % 80;
  const orbX = 50 + Math.sin(t * 0.6 + sceneIndex) * 18;
  const orbY = 30 + Math.cos(t * 0.45 + sceneIndex) * 12;
  const backdropRel = scene?.visual_asset?.backdrop_rel_path;
  const kenBurnsScale = interpolate(frame, [0, Math.max(1, durationInFrames)], [1.0, 1.07]);
  const kenBurnsShiftX = (sceneIndex % 2 === 0 ? 1 : -1) * interpolate(frame, [0, Math.max(1, durationInFrames)], [-10, 10]);

  // Deterministic lightweight particle positions (24 particles)
  const particles = Array.from({ length: 24 }, (_, idx) => {
    const seedX = ((idx * 173 + sceneIndex * 47) % 1000) / 10;
    const baseSeedY = ((idx * 293 + sceneIndex * 83) % 1920);
    const speed = 28 + (idx % 5) * 14;
    const y = (baseSeedY - frame * (speed / fps) + 19200) % 1920;
    const size = 4 + (idx % 4) * 3;
    const alpha = interpolate(Math.sin(t * 2.2 + idx), [-1, 1], [0.12, 0.55]);
    return { idx, x: seedX, y, size, alpha };
  });

  return (
    <AbsoluteFill
      style={{
        background: `radial-gradient(circle at ${orbX}% ${orbY}%, ${palette.bg_secondary} 0%, ${palette.bg_primary} 72%)`,
        overflow: "hidden",
      }}
    >
      {/* Scene-specific generated backdrop image (when available) with smooth Ken Burns motion */}
      {backdropRel ? (
        <Img
          src={staticFile(backdropRel)}
          style={{
            position: "absolute",
            inset: 0,
            width: "100%",
            height: "100%",
            objectFit: "cover",
            opacity: 0.88,
            transform: `scale(${kenBurnsScale}) translateX(${kenBurnsShiftX}px)`,
          }}
        />
      ) : null}

      {/* Subtle animated perspective grid */}
      <div
        style={{
          position: "absolute",
          inset: "-80px 0 0 0",
          backgroundImage: `linear-gradient(${palette.accent_primary}14 1px, transparent 1px), linear-gradient(90deg, ${palette.accent_primary}14 1px, transparent 1px)`,
          backgroundSize: "80px 80px",
          transform: `translateY(${gridOffsetY}px)`,
        }}
      />

      {/* Ambient glow halo (pure radial gradient; avoids CPU blur pass) */}
      <div
        style={{
          position: "absolute",
          width: 760,
          height: 760,
          borderRadius: "50%",
          left: `${orbX}%`,
          top: `${orbY}%`,
          transform: "translate(-50%, -50%)",
          background: `radial-gradient(circle, ${palette.accent_primary}28 0%, ${palette.accent_primary}0A 42%, transparent 70%)`,
        }}
      />

      {/* Drifting particles */}
      {particles.map((p) => (
        <div
          key={p.idx}
          style={{
            position: "absolute",
            left: `${p.x}%`,
            top: p.y,
            width: p.size,
            height: p.size,
            borderRadius: "50%",
            backgroundColor: p.idx % 2 === 0 ? palette.accent_primary : palette.accent_secondary,
            opacity: p.alpha,
          }}
        />
      ))}
    </AbsoluteFill>
  );
};
