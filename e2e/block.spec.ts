import { test, expect } from '@playwright/test';
import { route } from '../src/scripts/router';
import { fit, project, type Pose } from '../src/scripts/scene/camera';
import { FULL, arrange, createStand } from '../src/scripts/scene/cutaway';
import { createPace } from '../src/scripts/scene/pace';
import { GUILD, HERO, PEAK, WORDS_END, WORDS_START, type Shots } from '../src/scripts/scene/shots';
import { timeline } from '../src/scripts/scene/timeline';

// The maths behind the block, checked without a browser.

const BOX = { x: 40, y: 60, w: 700, h: 640 };
const path = (shots: Shots) =>
  timeline(shots.map(([p, pose, zoom]) => ({ at: p * 1000, shot: fit(pose, BOX, zoom) })));

/**
 * How much of each lit expert the reader can see: rays from the camera to a grid of points on its near faces, stopped
 * by any block that is still solid. Faces count by how squarely they face the reader.
 */
function visible(pose: Pose, word: string): number[] {
  const cells = new Float32Array(1024);
  const lit = route(word);
  for (const e of lit) cells[e * 2] = 1;
  const { at, gone } = arrange(pose, cells, 0, 0, createStand());
  const cp = Math.cos(pose.pitch);
  const eye = [-cp * Math.sin(pose.yaw), Math.sin(pose.pitch), cp * Math.cos(pose.yaw)].map(
    (x) => x * pose.dist,
  );
  const solid = [...Array(512).keys()].filter((j) => gone[j] < 0.5);
  const POINTS = [-0.75, -0.25, 0.25, 0.75];
  return lit.map((i) => {
    const centre = [at[i * 4], at[i * 4 + 1], at[i * 4 + 2]];
    let seen = 0;
    let total = 0;
    for (let axis = 0; axis < 3; axis++) {
      const facing = Math.abs(eye[axis] - centre[axis]);
      if (facing < FULL) continue;
      for (const u of POINTS)
        for (const v of POINTS) {
          const point = [...centre];
          point[axis] += Math.sign(eye[axis] - centre[axis]) * FULL;
          point[(axis + 1) % 3] += u * FULL;
          point[(axis + 2) % 3] += v * FULL;
          const ray = point.map((x, k) => x - eye[k]);
          const hidden = solid.some((j) => {
            if (j === i) return false;
            let near = 0;
            let far = 0.9995;
            for (let k = 0; k < 3; k++) {
              const a = (at[j * 4 + k] - at[j * 4 + 3] - eye[k]) / ray[k];
              const b = (at[j * 4 + k] + at[j * 4 + 3] - eye[k]) / ray[k];
              near = Math.max(near, Math.min(a, b));
              far = Math.min(far, Math.max(a, b));
            }
            return near < far;
          });
          total += facing;
          if (!hidden) seen += facing;
        }
    }
    return seen / total;
  });
}

const HEADLINE = ['Intelligence,', 'within', 'reach.'];
const SENTENCE = ['Make', 'more', 'of', 'the', 'hardware', 'we', 'have.'];
const window = (WORDS_END - WORDS_START) / SENTENCE.length;
const scenes = [
  ...HEADLINE.map((word, i) => ({ word, shots: HERO, from: i / 3, to: (i + 1) / 3 })),
  ...SENTENCE.map((word, i) => ({
    word,
    shots: PEAK,
    from: WORDS_START + i * window,
    to: WORDS_START + (i + 1) * window,
  })),
  { word: 'have.', shots: GUILD, from: 0.3, to: 1 },
];
for (const { word, shots, from, to } of scenes)
  test(`all ten experts of "${word}" can be counted (${from.toFixed(2)} to ${to.toFixed(2)})`, () => {
    const at = path(shots);
    for (const share of [0.05, 0.25, 0.5, 0.75, 0.95]) {
      const p = from + (to - from) * share;
      const seen = visible(at(p * 1000), word);
      expect(seen).toHaveLength(10);
      expect(Math.min(...seen), `at progress ${p.toFixed(3)}`).toBeGreaterThan(0.5);
    }
  });

test('the test above can fail: a solid lattice hides experts', () => {
  const cells = new Float32Array(1024);
  const { gone } = arrange(HERO[0][1], cells, 0, 0, createStand());
  expect(Math.max(...gone)).toBe(0); // Nothing dissolves while nothing is lit.
  const lit = route('Intelligence,');
  for (const e of lit) cells[e * 2] = 1;
  const cleared = arrange(HERO[0][1], cells, 0, 0, createStand()).gone;
  expect(cleared.filter((g) => g > 0.5).length).toBeGreaterThan(20);
  expect(Math.max(...lit.map((e) => cleared[e]))).toBe(0); // A lit expert never makes way.
});

test('a shot fits the block into the box the layout gives it', () => {
  for (const [, pose] of [...HERO, ...PEAK, ...GUILD]) {
    const shot = fit(pose, BOX);
    const x = 3.5 * (1 + pose.spread) + 0.5;
    const y = x + pose.split * 2.4;
    for (let i = 0; i < 8; i++) {
      const [px, py] = project(shot, i & 1 ? x : -x, i & 2 ? y : -y, i & 4 ? x : -x);
      expect(px).toBeGreaterThanOrEqual(BOX.x - 0.01);
      expect(px).toBeLessThanOrEqual(BOX.x + BOX.w + 0.01);
      expect(py).toBeGreaterThanOrEqual(BOX.y - 0.01);
      expect(py).toBeLessThanOrEqual(BOX.y + BOX.h + 0.01);
    }
  }
});

test('the camera turns one way only, and never past a shot', () => {
  for (const shots of [HERO, PEAK, GUILD]) {
    const at = path(shots);
    const first = shots[0][0] * 1000;
    const last = shots[shots.length - 1][0] * 1000;
    let before = at(first).yaw;
    for (let p = first; p <= last; p += 5) {
      const { yaw } = at(p);
      expect(yaw).toBeLessThanOrEqual(before + 1e-9);
      before = yaw;
    }
    for (const [p, pose] of shots) expect(at(p * 1000).yaw).toBeCloseTo(pose.yaw, 6);
  }
});

test('resolution drops only when that makes frames faster', () => {
  const run = (pace: ReturnType<typeof createPace>, ms: (ratio: number) => number) => {
    for (let i = 0; i < 400; i++) pace.tick(ms(pace.ratio));
    return pace.ratio;
  };
  expect(run(createPace(), () => 16.7)).toBe(2);
  expect(run(createPace(), () => 33.3)).toBe(2); // Capped at 30 frames a second: blurring would not help.
  expect(run(createPace(), (ratio) => 30 * (ratio / 2) ** 2)).toBe(1.5);
});
