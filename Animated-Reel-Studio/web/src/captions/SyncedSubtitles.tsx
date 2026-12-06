import React from "react";
import { interpolate, useCurrentFrame, useVideoConfig } from "remotion";
import { StylePalette, SubtitleCue } from "../types";

export const SyncedSubtitles: React.FC<{
  subtitles: SubtitleCue[];
  palette: StylePalette;
}> = ({ subtitles, palette }) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const currentSec = frame / fps;

  const activeCue = subtitles.find((c) => currentSec >= c.start && currentSec <= c.end + 0.08);
  if (!activeCue) {
    return null;
  }

  const cueLocalAge = Math.max(0, currentSec - activeCue.start);
  const popScale = interpolate(Math.min(0.12, cueLocalAge), [0, 0.12], [0.92, 1.0]);

  return (
    <div
      style={{
        position: "absolute",
        bottom: 270, // Safe margin above Reels/Shorts UI overlay
        left: 70,
        right: 70,
        zIndex: 40,
        display: "flex",
        justifyContent: "center",
        pointerEvents: "none",
      }}
    >
      <div
        style={{
          display: "flex",
          flexWrap: "wrap",
          justifyContent: "center",
          gap: "8px 18px",
          padding: "18px 28px",
          borderRadius: 22,
          backgroundColor: "rgba(5, 8, 20, 0.78)",
          border: `1.5px solid ${palette.accent_primary}44`,
          boxShadow: "0 12px 32px rgba(0,0,0,0.45)",
          transform: `scale(${popScale})`,
          maxWidth: 920,
        }}
      >
        {(activeCue.words && activeCue.words.length > 0
          ? activeCue.words
          : activeCue.text.split(/\s+/).map((w) => ({ word: w, start: activeCue.start, end: activeCue.end }))
        ).map((wObj, idx) => {
          const isSpokenNow = currentSec >= wObj.start - 0.03 && currentSec <= wObj.end + 0.05;
          return (
            <span
              key={`${wObj.word}-${idx}`}
              style={{
                fontSize: 44,
                fontWeight: 900,
                lineHeight: 1.25,
                display: "inline-block",
                padding: "0 2px",
                color: isSpokenNow ? palette.accent_secondary : palette.text_primary,
                transform: isSpokenNow ? "scale(1.08)" : "scale(1.0)",
                textShadow: isSpokenNow ? `0 0 18px ${palette.accent_secondary}88` : "0 2px 6px rgba(0,0,0,0.7)",
                transition: "none",
              }}
            >
              {wObj.word}
            </span>
          );
        })}
      </div>
    </div>
  );
};
