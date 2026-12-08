import React from "react";
import { AbsoluteFill, interpolate, useCurrentFrame, useVideoConfig } from "remotion";
import { fadeSlideUp, gsapEaseOut, springIn } from "../animations/motion";
import { AnimatedChart } from "../components/AnimatedChart";
import { AnimatedDiagram } from "../components/AnimatedDiagram";
import { CharacterIllustration } from "../components/CharacterIllustration";
import { InfographicSteps } from "../components/InfographicSteps";
import { KineticHeading } from "../components/KineticHeading";
import { ProceduralScene3D, ThreeVariant } from "../three/ProceduralScenes3D";
import { SceneSpec, StylePalette } from "../types";

const THREE_TEMPLATE_MAP: Record<string, ThreeVariant> = {
  hook_3d_hero: "hero_core",
  orbital_planet_3d: "orbital_planet",
  tech_object_3d: "tech_object",
  data_pillars_3d: "data_pillars",
  story_atmosphere: "monolith_orbit",
};

export const SceneRenderer: React.FC<{
  scene: SceneSpec;
  palette: StylePalette;
  isFirst: boolean;
}> = ({ scene, palette, isFirst }) => {
  const frame = useCurrentFrame();
  const { fps, durationInFrames } = useVideoConfig();

  // Entrance transition motion
  const enterP = gsapEaseOut(springIn(frame, fps, 0, 15));
  const exitOpacity = interpolate(
    frame,
    [Math.max(0, durationInFrames - 6), durationInFrames],
    [1, 0.85],
    { extrapolateLeft: "clamp", extrapolateRight: "clamp" }
  );

  let transitionTransform = "none";
  if (!isFirst && scene.transition === "wipe_up") {
    transitionTransform = `translateY(${interpolate(enterP, [0, 1], [65, 0])}px)`;
  } else if (scene.transition === "zoom_through") {
    transitionTransform = `scale(${interpolate(enterP, [0, 1], [0.92, 1])})`;
  }

  // Subtle continuous camera drift
  const camZoom = interpolate(frame, [0, Math.max(1, durationInFrames)], [1.0, 1.035]);
  const motif = scene.visual_brief?.motif || "";
  const threeVariant =
    THREE_TEMPLATE_MAP[scene.template] ||
    (motif === "orbital_cosmos" || motif === "gravity_waves" ? "orbital_planet" : undefined);
  const subMotion = fadeSlideUp(frame, fps, 8, 24);
  const diagramNodes =
    scene.text_overlays.bullets && scene.text_overlays.bullets.length >= 2
      ? scene.text_overlays.bullets
      : scene.visual_brief?.caption_keywords?.slice(0, 3).map((k) => k.toUpperCase()) || scene.main_objects;

  return (
    <AbsoluteFill
      style={{
        padding: "210px 68px 420px 68px",
        display: "flex",
        flexDirection: "column",
        justifyContent: "space-between",
        alignItems: "center",
        opacity: Math.min(enterP, exitOpacity),
        transform: `${transitionTransform} scale(${camZoom})`,
      }}
    >
      {/* Top Heading Block */}
      <div style={{ width: "100%", textAlign: "center" }}>
        {motif ? (
          <div
            style={{
              display: "inline-block",
              marginBottom: 14,
              padding: "6px 18px",
              borderRadius: 999,
              border: `1.5px solid ${palette.accent_primary}66`,
              background: "rgba(7, 11, 25, 0.65)",
              color: palette.accent_primary,
              fontSize: 20,
              fontWeight: 700,
              letterSpacing: 1.8,
              textTransform: "uppercase",
            }}
          >
            {motif.replace(/_/g, " ")}
          </div>
        ) : null}
        <KineticHeading
          heading={scene.text_overlays.heading || scene.visual_description}
          keyword={scene.text_overlays.highlight_keyword}
          palette={palette}
          fontSize={scene.template === "hook_3d_hero" ? 76 : 64}
        />
      </div>

      {/* Main Dynamic Visual Stage */}
      <div
        style={{
          width: "100%",
          flex: 1,
          display: "flex",
          flexDirection: "column",
          justifyContent: "center",
          alignItems: "center",
          marginTop: 28,
        }}
      >
        {threeVariant ? (
          <ProceduralScene3D variant={threeVariant} palette={palette} width={920} height={640} />
        ) : scene.template === "chart_stats" ? (
          <AnimatedChart
            palette={palette}
            statValue={scene.text_overlays.stat_value || "3x"}
            label={scene.text_overlays.highlight_keyword || "IMPACT"}
          />
        ) : scene.template === "animated_diagram" ? (
          <AnimatedDiagram palette={palette} nodes={diagramNodes} />
        ) : scene.template === "infographic_steps" ? (
          <InfographicSteps palette={palette} bullets={diagramNodes} />
        ) : scene.template === "cta_outro" ? (
          <div style={{ display: "flex", flexDirection: "column", alignItems: "center", gap: 28 }}>
            <CharacterIllustration palette={palette} />
            <div
              style={{
                padding: "22px 46px",
                borderRadius: 999,
                background: `linear-gradient(90deg, ${palette.accent_primary}, ${palette.accent_secondary})`,
                color: palette.bg_primary,
                fontSize: 38,
                fontWeight: 900,
                boxShadow: `0 12px 36px ${palette.accent_primary}55`,
                ...subMotion,
              }}
            >
              FOLLOW FOR MORE
            </div>
          </div>
        ) : (
          /* kinetic_statement fallback combines animated character + accent card */
          <div style={{ display: "flex", flexDirection: "column", alignItems: "center", gap: 24 }}>
            <CharacterIllustration palette={palette} />
            <div
              style={{
                padding: "26px 36px",
                borderRadius: 24,
                background: "rgba(255,255,255,0.06)",
                border: `2px solid ${palette.accent_secondary}55`,
                fontSize: 34,
                fontWeight: 700,
                color: palette.text_muted,
                textAlign: "center",
                maxWidth: 840,
                ...subMotion,
              }}
            >
              {scene.narration_text}
            </div>
          </div>
        )}
      </div>
    </AbsoluteFill>
  );
};
