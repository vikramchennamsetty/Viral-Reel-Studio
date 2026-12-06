import React from "react";
import { interpolate, useCurrentFrame, useVideoConfig } from "remotion";
import { gsapEaseOut, springIn } from "../animations/motion";
import { StylePalette } from "../types";

export const AnimatedDiagram: React.FC<{
  palette: StylePalette;
  nodes: string[];
}> = ({ palette, nodes }) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const labels = nodes.length >= 3 ? nodes.slice(0, 3) : ["Input Signal", "Core Engine", "Verified Output"];

  const lineProg = gsapEaseOut(springIn(frame, fps, 4));
  const pulsePos = ((frame / fps) * 0.7) % 1;
  const pulseY = interpolate(pulsePos, [0, 1], [90, 470]);

  return (
    <div style={{ width: "100%", display: "flex", flexDirection: "column", alignItems: "center", position: "relative" }}>
      <svg width="780" height="560" viewBox="0 0 780 560">
        {/* Animated connector path */}
        <line
          x1="390"
          y1="90"
          x2="390"
          y2="470"
          stroke={palette.accent_primary}
          strokeWidth="6"
          strokeDasharray="380"
          strokeDashoffset={interpolate(lineProg, [0, 1], [380, 0])}
          opacity={0.75}
        />
        {/* Traveling signal pulse */}
        <circle cx="390" cy={pulseY} r="14" fill={palette.accent_secondary} />

        {labels.map((lbl, idx) => {
          const p = gsapEaseOut(springIn(frame, fps, idx * 7));
          const cy = 90 + idx * 190;
          return (
            <g key={lbl} opacity={p} transform={`translate(0, ${interpolate(p, [0, 1], [20, 0])})`}>
              <rect
                x="110"
                y={cy - 48}
                width="560"
                height="96"
                rx="24"
                fill={palette.bg_secondary}
                stroke={idx === 1 ? palette.accent_secondary : palette.accent_primary}
                strokeWidth="3"
              />
              <circle cx="170" cy={cy} r="22" fill={idx === 1 ? palette.accent_secondary : palette.accent_primary} />
              <text x="170" y={cy + 8} textAnchor="middle" fill={palette.bg_primary} fontSize="24" fontWeight="900">
                {idx + 1}
              </text>
              <text x="220" y={cy + 10} fill={palette.text_primary} fontSize="34" fontWeight="800">
                {lbl}
              </text>
            </g>
          );
        })}
      </svg>
    </div>
  );
};
