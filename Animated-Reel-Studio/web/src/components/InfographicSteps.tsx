import React from "react";
import { CheckCircle2, Sparkles, Zap } from "lucide-react";
import { interpolate, useCurrentFrame, useVideoConfig } from "remotion";
import { gsapEaseOut, springIn } from "../animations/motion";
import { StylePalette } from "../types";

const ICONS = [Zap, Sparkles, CheckCircle2];

export const InfographicSteps: React.FC<{
  palette: StylePalette;
  bullets: string[];
}> = ({ palette, bullets }) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const items = bullets.length > 0 ? bullets.slice(0, 3) : ["Fast Execution", "Automated Checks", "Consistent Scale"];

  return (
    <div style={{ width: "100%", display: "flex", flexDirection: "column", gap: 26 }}>
      {items.map((item, idx) => {
        const prog = gsapEaseOut(springIn(frame, fps, idx * 6));
        const Icon = ICONS[idx % ICONS.length];
        return (
          <div
            key={`${item}-${idx}`}
            style={{
              display: "flex",
              alignItems: "center",
              gap: 24,
              padding: "28px 34px",
              borderRadius: 26,
              background: "rgba(255,255,255,0.06)",
              borderLeft: `8px solid ${idx === 1 ? palette.accent_secondary : palette.accent_primary}`,
              opacity: prog,
              transform: `translateX(${interpolate(prog, [0, 1], [-60, 0])}px)`,
            }}
          >
            <div
              style={{
                width: 64,
                height: 64,
                borderRadius: 18,
                backgroundColor: `${palette.accent_primary}22`,
                display: "flex",
                alignItems: "center",
                justifyContent: "center",
                flexShrink: 0,
              }}
            >
              <Icon size={34} color={idx === 1 ? palette.accent_secondary : palette.accent_primary} />
            </div>
            <div style={{ fontSize: 38, fontWeight: 800, color: palette.text_primary }}>{item}</div>
          </div>
        );
      })}
    </div>
  );
};
