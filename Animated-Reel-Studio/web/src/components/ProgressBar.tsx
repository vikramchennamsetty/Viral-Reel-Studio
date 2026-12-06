import React from "react";
import { useCurrentFrame, useVideoConfig } from "remotion";
import { StylePalette } from "../types";

export const ProgressBar: React.FC<{
  palette: StylePalette;
  category: string;
  sceneNumber: number;
  totalScenes: number;
}> = ({ palette, category, sceneNumber, totalScenes }) => {
  const frame = useCurrentFrame();
  const { durationInFrames } = useVideoConfig();
  const pct = Math.min(100, Math.max(0, (frame / Math.max(1, durationInFrames - 1)) * 100));

  return (
    <div
      style={{
        position: "absolute",
        top: 64,
        left: 64,
        right: 64,
        zIndex: 30,
        display: "flex",
        flexDirection: "column",
        gap: 18,
      }}
    >
      <div
        style={{
          width: "100%",
          height: 8,
          borderRadius: 99,
          backgroundColor: "rgba(255,255,255,0.14)",
          overflow: "hidden",
        }}
      >
        <div
          style={{
            width: `${pct}%`,
            height: "100%",
            borderRadius: 99,
            background: `linear-gradient(90deg, ${palette.accent_primary}, ${palette.accent_secondary})`,
          }}
        />
      </div>
      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
        <span
          style={{
            fontSize: 24,
            fontWeight: 700,
            letterSpacing: 1.8,
            textTransform: "uppercase",
            color: palette.accent_primary,
            backgroundColor: `${palette.accent_primary}1A`,
            border: `1.5px solid ${palette.accent_primary}55`,
            padding: "8px 20px",
            borderRadius: 999,
          }}
        >
          {category}
        </span>
        <span
          style={{
            fontSize: 24,
            fontWeight: 700,
            color: palette.text_muted,
            fontVariantNumeric: "tabular-nums",
          }}
        >
          {String(sceneNumber).padStart(2, "0")} / {String(totalScenes).padStart(2, "0")}
        </span>
      </div>
    </div>
  );
};
