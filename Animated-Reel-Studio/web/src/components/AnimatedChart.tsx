import React from "react";
import { interpolate, useCurrentFrame, useVideoConfig } from "remotion";
import { gsapEaseOut, springIn } from "../animations/motion";
import { StylePalette } from "../types";

export const AnimatedChart: React.FC<{
  palette: StylePalette;
  statValue: string;
  label: string;
}> = ({ palette, statValue, label }) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();

  const bars = [
    { name: "Before", targetH: 130, color: palette.text_muted },
    { name: "Stage 2", targetH: 230, color: palette.accent_primary },
    { name: "Now", targetH: 360, color: palette.accent_secondary },
  ];

  const cardProg = gsapEaseOut(springIn(frame, fps, 2));
  const numMatch = statValue.match(/(\d+(?:\.\d+)?)/);
  const suffix = numMatch ? statValue.replace(numMatch[1], "") : "";
  const targetNum = numMatch ? parseFloat(numMatch[1]) : 0;
  const countVal = numMatch ? Math.round(interpolate(cardProg, [0, 1], [0, targetNum])) : 0;
  const displayStat = numMatch ? `${countVal}${suffix}` : statValue || "3x";

  return (
    <div
      style={{
        width: "100%",
        padding: 40,
        borderRadius: 32,
        background: "rgba(10, 18, 42, 0.85)",
        border: `2px solid ${palette.accent_primary}44`,
        opacity: cardProg,
        transform: `scale(${interpolate(cardProg, [0, 1], [0.92, 1])})`,
      }}
    >
      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "baseline", marginBottom: 32 }}>
        <div
          style={{
            fontSize: 104,
            fontWeight: 900,
            color: palette.accent_secondary,
            lineHeight: 1,
            textShadow: `0 0 30px ${palette.accent_secondary}55`,
          }}
        >
          {displayStat}
        </div>
        <div style={{ fontSize: 28, fontWeight: 700, color: palette.text_muted }}>{label}</div>
      </div>

      {/* SVG Animated Bar + Trend Line */}
      <svg width="100%" height="390" viewBox="0 0 760 390">
        {[90, 190, 290].map((y) => (
          <line key={y} x1="20" y1={y} x2="740" y2={y} stroke="rgba(255,255,255,0.1)" strokeWidth="2" strokeDasharray="8 8" />
        ))}
        {bars.map((b, i) => {
          const bp = gsapEaseOut(springIn(frame, fps, 6 + i * 5));
          const h = b.targetH * bp;
          const x = 90 + i * 220;
          const y = 340 - h;
          return (
            <g key={b.name}>
              <rect x={x} y={y} width="120" height={h} rx="18" fill={b.color} opacity={0.92} />
              <text x={x + 60} y="378" textAnchor="middle" fill={palette.text_muted} fontSize="24" fontWeight="700">
                {b.name}
              </text>
            </g>
          );
        })}
      </svg>
    </div>
  );
};
