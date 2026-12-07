// Start previews on the Blender frame used for each poster. The full video includes the approach.
const posterTimes = {
  dash: 3.56,
  wall: 4.38,
  gap: 8.8,
  cat: 3.2,
  hurdle: 3.58,
  climb: 5.22,
  speed: 3.56,
  drop: 22.08,
  step: 2.26,
};

export function motionMedia(kind) {
  const base = new URL(`../../media/motions/${kind}`, import.meta.url).href;
  const video = base + '.mp4';
  return { poster: base + '.webp', video, preview: video + '#t=' + posterTimes[kind] };
}
