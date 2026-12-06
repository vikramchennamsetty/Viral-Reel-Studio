import gsap from "gsap";
import { interpolate, spring } from "remotion";

export const springIn = (frame: number, fps: number, delay = 0, damping = 14) =>
  spring({
    frame: Math.max(0, frame - delay),
    fps,
    config: { damping, stiffness: 120, mass: 0.8 },
  });

export const gsapEaseOut = (progress: number): number => {
  const clamped = Math.max(0, Math.min(1, progress));
  return gsap.parseEase("power3.out")(clamped);
};

export const gsapElasticPop = (progress: number): number => {
  const clamped = Math.max(0, Math.min(1, progress));
  return gsap.parseEase("back.out(1.7)")(clamped);
};

export const fadeSlideUp = (frame: number, fps: number, delay = 0, distance = 36) => {
  const prog = springIn(frame, fps, delay);
  const eased = gsapEaseOut(prog);
  return {
    opacity: interpolate(eased, [0, 1], [0, 1]),
    transform: `translateY(${interpolate(eased, [0, 1], [distance, 0])}px)`,
  };
};
