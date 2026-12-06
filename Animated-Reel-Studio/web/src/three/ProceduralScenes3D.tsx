import React, { useMemo } from "react";
import { ThreeCanvas } from "@remotion/three";
import { useCurrentFrame, useVideoConfig } from "remotion";
import { StylePalette } from "../types";

export type ThreeVariant =
  | "hero_core"
  | "orbital_planet"
  | "tech_object"
  | "data_pillars"
  | "monolith_orbit";

const MovingCameraRig: React.FC<{ variant: ThreeVariant; t: number }> = ({ variant, t }) => {
  const camX =
    variant === "orbital_planet"
      ? Math.sin(t * 0.45) * 1.4
      : variant === "data_pillars"
        ? Math.sin(t * 0.35) * 0.9
        : Math.sin(t * 0.5) * 0.7;
  const camY =
    variant === "data_pillars"
      ? 1.2 + Math.min(1.4, t * 0.25)
      : variant === "hero_core"
        ? 0.4 + Math.cos(t * 0.4) * 0.35
        : 0.35;
  const camZ = variant === "hero_core" ? Math.max(4.2, 6.2 - t * 0.3) : 5.4;

  // Imperatively adjust camera inside render loop deterministically via props on scene group instead
  return (
    <group position={[-camX * 0.25, -camY * 0.2, 6.0 - camZ]} />
  );
};

const SceneMesh: React.FC<{ variant: ThreeVariant; palette: StylePalette }> = ({ variant, palette }) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const t = frame / fps;

  const starPositions = useMemo(() => {
    const pts: [number, number, number][] = [];
    for (let i = 0; i < 42; i++) {
      const a = i * 2.39996;
      const r = 2.6 + (i % 5) * 0.55;
      pts.push([Math.cos(a) * r, ((i % 7) - 3) * 0.75, Math.sin(a) * r - 1.5]);
    }
    return pts;
  }, []);

  const rotY = t * 0.85;
  const rotX = Math.sin(t * 0.6) * 0.28;
  const bobY = Math.sin(t * 1.6) * 0.18;

  return (
    <group position={[0, bobY, 0]}>
      <ambientLight intensity={0.65} />
      <directionalLight position={[4, 6, 5]} intensity={1.4} color={palette.accent_primary} />
      <pointLight position={[-4, -3, 3]} intensity={1.1} color={palette.accent_secondary} />

      <MovingCameraRig variant={variant} t={t} />

      {/* Orbiting particle nodes */}
      <group rotation={[0, t * 0.22, 0]}>
        {starPositions.map((pos, idx) => (
          <mesh key={idx} position={pos}>
            <octahedronGeometry args={[0.045, 0]} />
            <meshStandardMaterial
              color={idx % 2 === 0 ? palette.accent_primary : palette.accent_secondary}
              emissive={idx % 2 === 0 ? palette.accent_primary : palette.accent_secondary}
              emissiveIntensity={0.6}
            />
          </mesh>
        ))}
      </group>

      {variant === "orbital_planet" && (
        <group rotation={[0.25, rotY * 0.7, 0.15]}>
          <mesh>
            <icosahedronGeometry args={[1.35, 2]} />
            <meshStandardMaterial
              color={palette.accent_primary}
              emissive={palette.bg_secondary}
              roughness={0.35}
              metalness={0.4}
              flatShading
            />
          </mesh>
          <mesh rotation={[Math.PI / 2.3, 0.2, rotY]}>
            <torusGeometry args={[2.15, 0.08, 12, 48]} />
            <meshStandardMaterial
              color={palette.accent_secondary}
              emissive={palette.accent_secondary}
              emissiveIntensity={0.7}
            />
          </mesh>
          <mesh position={[Math.cos(t * 1.5) * 2.25, 0.2, Math.sin(t * 1.5) * 2.25]}>
            <sphereGeometry args={[0.22, 16, 16]} />
            <meshStandardMaterial color="#FFFFFF" emissive={palette.accent_primary} emissiveIntensity={0.8} />
          </mesh>
        </group>
      )}

      {variant === "tech_object" && (
        <group rotation={[rotX, rotY, 0]}>
          <mesh>
            <boxGeometry args={[1.55, 1.55, 1.55]} />
            <meshStandardMaterial color={palette.bg_secondary} metalness={0.7} roughness={0.2} />
          </mesh>
          <mesh rotation={[0.6, rotY * 1.2, 0.4]}>
            <icosahedronGeometry args={[1.75, 1]} />
            <meshStandardMaterial color={palette.accent_primary} wireframe emissive={palette.accent_primary} emissiveIntensity={0.8} />
          </mesh>
          {[0, 1, 2, 3].map((i) => {
            const ang = t * 1.4 + (i * Math.PI) / 2;
            return (
              <mesh key={i} position={[Math.cos(ang) * 2.1, Math.sin(ang * 1.3) * 0.6, Math.sin(ang) * 2.1]}>
                <octahedronGeometry args={[0.22, 0]} />
                <meshStandardMaterial color={palette.accent_secondary} emissive={palette.accent_secondary} emissiveIntensity={0.8} />
              </mesh>
            );
          })}
        </group>
      )}

      {variant === "data_pillars" && (
        <group rotation={[0.28, -0.45 + Math.sin(t * 0.5) * 0.25, 0]} position={[0, -0.9, 0]}>
          {[0.9, 1.5, 2.2, 2.9, 2.4].map((targetH, idx) => {
            const grow = Math.min(1, t * 0.85 + 0.15) * (0.9 + 0.1 * Math.sin(t * 2 + idx));
            const h = targetH * grow;
            const x = (idx - 2) * 0.85;
            return (
              <mesh key={idx} position={[x, h / 2, 0]}>
                <boxGeometry args={[0.56, h, 0.56]} />
                <meshStandardMaterial
                  color={idx >= 3 ? palette.accent_secondary : palette.accent_primary}
                  emissive={idx >= 3 ? palette.accent_secondary : palette.accent_primary}
                  emissiveIntensity={0.35}
                  metalness={0.35}
                  roughness={0.3}
                />
              </mesh>
            );
          })}
        </group>
      )}

      {variant === "monolith_orbit" && (
        <group rotation={[0.1, rotY * 0.6, 0]}>
          <mesh>
            <boxGeometry args={[1.1, 2.8, 0.45]} />
            <meshStandardMaterial color="#18181B" metalness={0.85} roughness={0.18} />
          </mesh>
          <mesh rotation={[Math.PI / 2, 0, t]}>
            <torusGeometry args={[1.95, 0.045, 10, 40]} />
            <meshStandardMaterial color={palette.accent_primary} emissive={palette.accent_primary} emissiveIntensity={0.9} />
          </mesh>
        </group>
      )}

      {variant === "hero_core" && (
        <group rotation={[rotX, rotY, 0]}>
          <mesh>
            <torusKnotGeometry args={[1.05, 0.3, 64, 12]} />
            <meshStandardMaterial
              color={palette.accent_primary}
              emissive={palette.accent_primary}
              emissiveIntensity={0.4}
              metalness={0.55}
              roughness={0.22}
              wireframe
            />
          </mesh>
          <mesh>
            <icosahedronGeometry args={[0.72, 1]} />
            <meshStandardMaterial
              color={palette.accent_secondary}
              emissive={palette.accent_secondary}
              emissiveIntensity={0.65}
              flatShading
            />
          </mesh>
        </group>
      )}
    </group>
  );
};

export const ProceduralScene3D: React.FC<{
  variant: ThreeVariant;
  palette: StylePalette;
  width?: number;
  height?: number;
}> = ({ variant, palette, width = 920, height = 640 }) => {
  const renderW = 640;
  const renderH = Math.round((height / width) * renderW);
  return (
    <div style={{ width, height, borderRadius: 28, overflow: "hidden", display: "flex", alignItems: "center", justifyContent: "center" }}>
      <div style={{ width: renderW, height: renderH, transform: `scale(${width / renderW})`, transformOrigin: "center" }}>
        <ThreeCanvas width={renderW} height={renderH} dpr={1} camera={{ position: [0, 0.4, 5.6], fov: 44 }}>
          <SceneMesh variant={variant} palette={palette} />
        </ThreeCanvas>
      </div>
    </div>
  );
};
