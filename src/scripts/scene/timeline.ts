// A scroll position goes in, a camera shot comes out. Shots are pinned to scroll positions and joined by a
// monotone cubic (Fritsch and Carlson), so the camera never overshoots a shot and never stops dead at one.
import type { Shot } from './camera';

const CHANNELS = [
  'cx',
  'cy',
  'scale',
  'yaw',
  'pitch',
  'dist',
  'spread',
  'split',
  'dim',
] as const satisfies readonly (keyof Shot)[];

export interface Key {
  /** Scroll position in CSS px. */
  at: number;
  shot: Shot;
}

function tangents(xs: number[], ys: number[]): number[] {
  const n = xs.length;
  const slope = Array.from({ length: n - 1 }, (_, i) => (ys[i + 1] - ys[i]) / (xs[i + 1] - xs[i]));
  const m = ys.map((_, i) => {
    if (i === 0 || i === n - 1) return 0;
    return slope[i - 1] * slope[i] <= 0 ? 0 : (slope[i - 1] + slope[i]) / 2;
  });
  for (let i = 0; i < n - 1; i++) {
    if (slope[i] === 0) {
      m[i] = 0;
      m[i + 1] = 0;
      continue;
    }
    const a = m[i] / slope[i];
    const b = m[i + 1] / slope[i];
    const s = a * a + b * b;
    if (s > 9) {
      const t = 3 / Math.sqrt(s);
      m[i] = t * a * slope[i];
      m[i + 1] = t * b * slope[i];
    }
  }
  return m;
}

export function timeline(keys: Key[]): (at: number) => Shot {
  const sorted = [...keys]
    .sort((a, b) => a.at - b.at)
    .filter((k, i, all) => i === 0 || k.at - all[i - 1].at > 0.5);
  const xs = sorted.map((k) => k.at);
  const tracks = CHANNELS.map((c) => {
    const ys = sorted.map((k) => k.shot[c]);
    return { c, ys, m: ys.length > 1 ? tangents(xs, ys) : [0] };
  });
  return (at) => {
    const out = { ...sorted[0].shot };
    if (sorted.length < 2 || at <= xs[0]) return out;
    let i = xs.length - 2;
    while (i > 0 && at < xs[i]) i--;
    const h = xs[i + 1] - xs[i];
    const t = Math.min(1, (at - xs[i]) / h);
    const t2 = t * t;
    const t3 = t2 * t;
    for (const { c, ys, m } of tracks)
      out[c] =
        (2 * t3 - 3 * t2 + 1) * ys[i] +
        (t3 - 2 * t2 + t) * h * m[i] +
        (3 * t2 - 2 * t3) * ys[i + 1] +
        (t3 - t2) * h * m[i + 1];
    return out;
  };
}
