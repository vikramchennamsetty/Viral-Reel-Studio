import React from "react";
import { interpolate, useCurrentFrame, useVideoConfig } from "remotion";
import { StylePalette } from "../types";

export const CharacterIllustration: React.FC<{
  palette: StylePalette;
  mood?: string;
}> = ({ palette }) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const t = frame / fps;
  const floatY = Math.sin(t * 2.4) * 10;
  const headTilt = Math.sin(t * 1.6) * 4;
  const waveAngle = Math.sin(t * 3.8) * 14;
  const pulseR = interpolate(Math.sin(t * 3), [-1, 1], [115, 132]);

  return (
    <svg width="420" height="420" viewBox="0 0 420 420" style={{ transform: `translateY(${floatY}px)` }}>
      {/* Ambient aura */}
      <circle cx="210" cy="210" r={pulseR} fill={`${palette.accent_primary}1A`} stroke={palette.accent_primary} strokeWidth="2" opacity={0.7} />
      {/* Shoulders / torso */}
      <path
        d="M 115 350 C 115 265, 305 265, 305 350 Z"
        fill={palette.bg_secondary}
        stroke={palette.accent_primary}
        strokeWidth="4"
      />
      {/* Gesture arm */}
      <g transform={`rotate(${waveAngle} 285 280)`}>
        <line x1="285" y1="280" x2="345" y2="215" stroke={palette.accent_secondary} strokeWidth="14" strokeLinecap="round" />
        <circle cx="350" cy="208" r="14" fill={palette.accent_secondary} />
      </g>
      {/* Head & visor */}
      <g transform={`rotate(${headTilt} 210 185)`}>
        <circle cx="210" cy="175" r="68" fill={palette.bg_primary} stroke={palette.accent_primary} strokeWidth="5" />
        <rect x="162" y="156" width="96" height="34" rx="17" fill={palette.accent_primary} opacity={0.9} />
        <circle cx="188" cy="173" r="6" fill={palette.bg_primary} />
        <circle cx="232" cy="173" r="6" fill={palette.bg_primary} />
      </g>
    </svg>
  );
};
