import React from "react";
import { interpolate, useCurrentFrame, useVideoConfig } from "remotion";
import { gsapElasticPop, springIn } from "../animations/motion";
import { StylePalette } from "../types";

export const KineticHeading: React.FC<{
  heading: string;
  keyword?: string;
  palette: StylePalette;
  fontSize?: number;
  align?: "left" | "center";
}> = ({ heading, keyword, palette, fontSize = 68, align = "center" }) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const words = heading.split(/\s+/).filter(Boolean);
  const cleanKw = (keyword || "").replace(/[^a-zA-Z0-9]/g, "").toLowerCase();

  return (
    <div
      style={{
        display: "flex",
        flexWrap: "wrap",
        justifyContent: align === "center" ? "center" : "flex-start",
        gap: "12px 18px",
        lineHeight: 1.12,
      }}
    >
      {words.map((word, idx) => {
        const p = springIn(frame, fps, idx * 3, 13);
        const pop = gsapElasticPop(p);
        const isKw = cleanKw && word.replace(/[^a-zA-Z0-9]/g, "").toLowerCase() === cleanKw;
        return (
          <span
            key={`${word}-${idx}`}
            style={{
              fontSize,
              fontWeight: 900,
              color: isKw ? palette.bg_primary : palette.text_primary,
              backgroundColor: isKw ? palette.accent_secondary : "transparent",
              padding: isKw ? "4px 18px" : "0",
              borderRadius: isKw ? 14 : 0,
              boxShadow: isKw ? `0 8px 28px ${palette.accent_secondary}66` : "none",
              opacity: interpolate(p, [0, 1], [0, 1]),
              transform: `translateY(${interpolate(pop, [0, 1], [28, 0])}px) scale(${interpolate(pop, [0, 1], [0.88, 1])})`,
              display: "inline-block",
            }}
          >
            {word}
          </span>
        );
      })}
    </div>
  );
};
